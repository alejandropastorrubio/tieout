"""The paid run: four Mistral models, two ways of asking, the same 500 questions.

    uv run python -m tieout.study                    # shows what it would cost and sends nothing
    uv run python -m tieout.study --limit 80         # asks the first 10 questions, then stops
    uv run python -m tieout.study --limit 80 --rest  # asks the others
    uv run python -m tieout.study --report           # shows the results so far and sends nothing

`--limit` is in US dollars and covers the whole study, so a run that continues
does not start from zero. Before each request the most it could cost is set
aside: every byte of it as a token, and a reply of `max_tokens`. If that would go
over the limit, the request is not sent. A request that gets no answer may have
been billed all the same, so what was set aside for it stays counted.

Each model and way of asking has its own file in results/study/, with one line
per reply, written before the next question is asked. A stopped run continues
from those files. The four models work at the same time, one question each.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import threading
import time
import urllib.error
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path
from typing import Callable

from . import mistral
from .evaluate import PAID_LEGEND, legend, pct, evaluate, table
from .exam import Question, build
from .facts import Store
from .mistral import ApiError, MistralModel, Prompt
from .model import ReplayModel, retrieve
from .prompts import WAYS
from .recording import PRICES, cost, costs, exam_id, line, verify

OUT = Path(__file__).resolve().parents[2] / "results"
FIRST = 10  # questions of the first run, for each model and way of asking
GUESS = 1_500  # tokens in a reply, until the first questions show how long the replies are
PAUSES = (60, 300, 900)  # seconds to wait before asking again, if the API stays busy through all the tries of `post`


class Stop(Exception):
    """Ends the run. What was recorded stays, and the same command continues from there."""


# Files that a crash can cut


def whole_lines(path: Path) -> str:
    """The text of a file of JSON lines, without a last line that a crash cut in half."""
    data = path.read_bytes() if path.exists() else b""
    lines, end, tail = data.rpartition(b"\n")
    try:
        json.loads(tail)
    except ValueError:
        return (lines + end).decode()
    return data.decode() + "\n"  # the line is whole and only its line break is missing


def mend(path: Path) -> None:
    """Makes the file end with a whole line, so that the next one is not joined to half of another."""
    if path.exists():
        whole, size = len(whole_lines(path).encode()), path.stat().st_size
        if whole < size:
            os.truncate(path, whole)
        elif whole > size:
            append(path, "\n")


def append(path: Path, text: str) -> None:
    """Returns once the text is on the disk, so that a crash after it loses nothing."""
    with open(path, "a", newline="\n") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())


def lock(path: Path):
    """An open file that no other process can lock until this one closes it or ends."""
    path.parent.mkdir(parents=True, exist_ok=True)
    f = open(path, "w")
    try:
        try:
            import fcntl
        except ImportError:  # Windows
            import msvcrt
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        raise Stop(f"another run is already using {path.parent}") from None
    return f


# Money


def prices() -> str:
    return "\n".join([
        "US dollars per million tokens:", "", f"  {'model':<20}{'input':>8}{'seen before':>13}{'output':>8}",
        *(f"  {m:<20}{p.input:>8}{p.cached:>13}{p.output:>8}" for m, p in PRICES.items()), "",
        "NOT CONFIRMED: these prices come from search excerpts, not from Mistral's own page, and for mistral-large-4",
        "the sources disagree. The expected cost and the limit are only right if the prices are. Compare them with",
        "Mistral's price list before you start, and correct them in src/tieout/recording.py if they differ.", ""])


class Budget:
    """What the study has spent, across runs, and the limit it stays under.

    A request is written down before it is sent, at the most it could cost, and
    again when its cost is known. After a crash or a lost connection it stays
    counted at the most it could cost.
    """

    def __init__(self, path: Path, limit: float, recorded: float = 0.0):
        self.path, self.limit = path, limit
        self.paid, self.set_aside, self.last = 0.0, {}, 0
        self._busy = threading.RLock()
        for n, text in enumerate(whole_lines(path).splitlines(), 1):
            try:
                row = json.loads(text)
                self.last = max(self.last, row["request"])
                if "cost" in row:
                    del self.set_aside[row["request"]]
                    self.paid += row["cost"]
                else:
                    self.set_aside[row["request"]] = 0.0 + row["at_most"]
            except (KeyError, TypeError, ValueError):
                raise ValueError(f"{path}: line {n} is damaged, so what was spent is not known") from None
        # The file is not in git. If it is lost, what the recorded replies cost still counts.
        self.paid = max(self.paid, recorded)

    @property
    def total(self) -> float:
        with self._busy:
            return self.paid + sum(self.set_aside.values())

    def reserve(self, most: float) -> int:
        """Sets the money aside, or raises Stop. Returns the number of the request."""
        with self._busy:
            if self.total + most > self.limit:
                raise Stop(f"${self.total:,.4f} is spent or set aside, and the next request could cost up to "
                           f"${most:,.4f}, which would go over the limit of ${self.limit:,.2f}. A higher limit goes on")
            self._write({"request": self.last + 1, "at_most": most})
            self.last += 1
            self.set_aside[self.last] = most
            return self.last

    def settle(self, request: int, spent: float) -> None:
        with self._busy:
            self._write({"request": request, "cost": spent})
            del self.set_aside[request]
            self.paid += spent

    def _write(self, row: dict) -> None:
        try:
            append(self.path, json.dumps(row) + "\n")
        except OSError as e:  # as an OSError, `post` would take it for a lost connection and try again
            raise Stop(f"cannot write {self.path}: {e.strerror}") from None


def rough_tokens(messages: list[dict]) -> float:
    """Mistral's published tokenizer makes a token of every digit. In lists of figures, what is left
    comes to about one token for every three characters."""
    text = json.dumps(messages, ensure_ascii=False)
    digits = sum(map(text.count, "0123456789"))
    return digits + (len(text) - digits) / 3


# The study


class Study:
    """The recordings in `folder`, checked against the exam and the prompts the code has now."""

    def __init__(self, store: Store, questions: list[Question], ways: dict[str, Prompt], folder: Path):
        self.store, self.questions, self.ways, self.folder = store, questions, ways, folder
        self.exam = exam_id(questions)
        self.first = questions[::max(1, len(questions) // FIRST)][:FIRST]  # some of every kind
        # The others go company by company, because the API bills text it saw shortly before at a lower price.
        rest = [q for q in questions if q not in self.first]
        self.order = self.first + sorted(rest, key=lambda q: q.scope.cik)
        self.parts = [(asked, way) for asked in PRICES for way in ways]
        self.rough = {(way, q.text): rough_tokens(prompt(q.text, retrieve(store, q)))
                      for way, prompt in ways.items() for q in questions}
        self.read()

    def path(self, asked: str, way: str) -> Path:
        return self.folder / f"{asked}.{way}.jsonl"

    def read(self) -> None:
        self.recordings = {}
        for part in self.parts:
            path = self.path(*part)
            try:
                self.recordings[part] = found = ReplayModel.read(whole_lines(path))
                if found.rows and (holds := verify(found, self.store, self.questions, self.ways)) != part:
                    raise ValueError(f"it holds the replies of {', '.join(holds)}")
            except ValueError as e:
                raise ValueError(f"{path}: {e}") from None

    def left(self, part: tuple[str, str], among: list[Question] | None = None) -> list[Question]:
        """The questions without a reply, in the order they are asked."""
        return [q for q in (self.order if among is None else among) if q.text not in self.recordings[part].answers]

    def first_left(self) -> bool:
        return any(self.left(part, self.first) for part in self.parts)

    def recorded_cost(self) -> float:
        return sum(sum(costs(r).values()) for r in self.recordings.values())

    # What is left, in dollars and seconds

    def expected(self, part: tuple[str, str], questions: list[Question]) -> float:
        """At the full input price: whether the API bills any text at the lower price is not known before."""
        asked, way = part
        rows, stretch, reply = self.recordings[part].rows, 1.0, GUESS
        if len(rows) >= len(self.first):
            stretch = sum(r["prompt_tokens"] for r in rows.values()) / sum(self.rough[way, text] for text in rows)
            reply = sum(r["completion_tokens"] for r in rows.values()) / len(rows)
        return cost(asked, stretch * sum(self.rough[way, q.text] for q in questions), reply * len(questions))

    def hours(self) -> float | None:
        """Until the slowest model is done, or None before every part has its first questions."""
        by_model = dict.fromkeys(PRICES, 0.0)
        for part, recording in self.recordings.items():
            if self.left(part, self.first):
                return None
            each = sum(r["seconds"] for r in recording.rows.values()) / len(recording.rows)
            by_model[part[0]] += each * len(self.left(part)) / 3600
        return max(by_model.values())

    def plan(self, budget: Budget) -> str:
        out = [f"  {'model':<20}{'way of asking':<16}{'recorded':>12}{'first ' + str(len(self.first)):>10}{'the rest':>10}"]
        sums = [0.0, 0.0]
        for part in self.parts:
            first = self.left(part, self.first)
            rest = [q for q in self.left(part) if q not in first]
            each = [self.expected(part, first), self.expected(part, rest)]
            sums = [a + b for a, b in zip(sums, each)]
            done = f"{len(self.recordings[part].answers)} of {len(self.questions)}"
            out.append(f"  {part[0]:<20}{part[1]:<16}{done:>12}" + "".join(f"{'$' + format(x, ',.2f'):>10}" for x in each))
        out += [f"  {'expected cost':<48}" + "".join(f"{'$' + format(x, ',.2f'):>10}" for x in sums), ""]
        if self.first_left():
            sent = sum(self.rough.values()) / len(self.rough)
            out.append(f"Until the first {len(self.first)} questions are in, this rests on a guess: about {sent:,.0f} tokens to send for "
                       f"each\nquestion, with every figure of the company, and {GUESS:,} in each reply.")
        elif hours := self.hours():
            out.append(f"The rest should take about {hours:.1f} hours, if it goes as fast as so far.")
        lost = sum(budget.set_aside.values())
        out.append(f"Spent so far: ${budget.total:,.2f}" + (
            f", with ${lost:,.2f} for requests that got no answer, counted at the most they could cost" if lost else "") + ".")
        return "\n".join(out)

    # Asking

    def run(self, questions: list[Question], budget: Budget, open_url: Callable, say: Callable[[str], None]) -> None:
        """Asks what is left of `questions`. Raises Stop, ApiError or KeyboardInterrupt if it ends before."""
        stopping, why = threading.Event(), []

        def stop(reason: BaseException) -> None:
            if not stopping.is_set():
                why.append(reason)
                stopping.set()
                say("Stopping. Waiting for the last replies. Ctrl-C now would lose them, and they may be billed all the same.")

        def work(asked: str) -> None:
            try:
                for way in self.ways:
                    left = self.left((asked, way), questions)
                    for n, q in enumerate(left, 1):
                        if stopping.is_set():
                            return
                        self._ask(asked, way, q, budget, open_url, stopping, say)
                        if n % 50 == 0 or n == len(left):
                            say(f"{asked}, {way}: {n} of {len(left)} asked. "
                                f"Spent ${budget.total:,.2f} of ${budget.limit:,.2f}.")
            except BaseException as e:  # raised again below, once the other models have stopped too
                stop(e)

        pool = ThreadPoolExecutor(len(PRICES))
        try:
            wait([pool.submit(work, asked) for asked in PRICES])
        except KeyboardInterrupt as e:
            stop(e)
        try:
            pool.shutdown()
        except KeyboardInterrupt:  # a second time. What is set aside for the open requests stays counted
            os._exit(130)
        if why:
            raise why[0]

    def _ask(self, asked: str, way: str, q: Question, budget: Budget, open_url: Callable,
             stopping: threading.Event, say: Callable[[str], None]) -> None:
        requests = []  # the numbers of those that could still be billed

        def send(request, timeout):  # once for every try, because each could be billed
            if stopping.is_set():
                raise Stop
            requests.append(budget.reserve(cost(asked, len(request.data), model.max_tokens)))
            try:
                return open_url(request, timeout=timeout)
            except urllib.error.URLError as e:
                # Refused by the API, or never sent: urllib raises other errors once the request is out. From
                # 504 on, a gateway gave up waiting, and the model may have written a reply that never came.
                if getattr(e, "code", 0) < 504:
                    budget.settle(requests.pop(), 0.0)
                raise

        def pause(seconds):
            if stopping.wait(seconds):
                raise Stop

        model = MistralModel(asked, self.ways[way], send=lambda payload: mistral.post(payload, send, pause))
        facts, started = retrieve(self.store, q), time.monotonic()
        for seconds in (*PAUSES, None):
            try:
                reply = model.ask(q.text, facts)
                break
            except ApiError as e:
                if e.status not in mistral.BUSY or seconds is None:
                    raise
                say(f"{asked}: the API is busy (HTTP {e.status}). Asking again in {seconds // 60} min.")
                pause(seconds)
        append(self.path(asked, way), line(q, reply, asked, way, model.request(q.text, facts), self.exam,
                                           time.monotonic() - started))
        budget.settle(requests.pop(), cost(asked, reply.prompt_tokens, reply.completion_tokens, reply.cached_tokens))

    # Results

    def summary(self) -> tuple[list[str], list[str]]:
        """The table of the study, and one table per model and way of asking with every kind of question."""
        rows = ["| Model | Way of asking | Answers | Correct, no gate | Wrong number shown, no gate "
                "| Wrong number shown, with gate | Right number withheld | Refused | Of those, wrongly | Unreadable | Cost |",
                "|---|---|" + "---:|" * 9]
        details = []
        for part, recording in self.recordings.items():
            if not recording.rows:
                continue
            asked = [q for q in self.questions if q.text in recording.answers]
            scores = evaluate(recording, self.store, asked, costs(recording))
            s = scores["all"]
            names = sorted({r["model"] for r in recording.rows.values()})
            name = part[0] if names == [part[0]] else f"{part[0]} (in the replies: {', '.join(names)})"
            rows.append(f"| {name} | {part[1]} | {s.questions} | {pct(s.correct, s.questions)} "
                        f"| {pct(s.wrong, s.questions)} | {pct(s.shown_wrong, s.questions)} | {s.withheld_correct} "
                        f"| {s.refused} | {s.refused_wrongly} | {s.unreadable} | ${s.cost:,.2f} |")
            details += ["", *table(f"{part[0]}, {part[1]}", scores)]
        return rows, details

    def report(self) -> str:
        """results/study.md, once every question is answered."""
        rows, details = self.summary()
        return "\n".join(["# Four Mistral models on the exam", "",
                          "Generated by `uv run python -m tieout.study --report`. Do not edit by hand.", "",
                          f"{legend(self.questions)} {PAID_LEGEND} The two ways of asking are in "
                          "`src/tieout/prompts.py`.", "", *rows, *details, ""])


def dollars(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        value = math.nan
    if not 0 < value < math.inf:
        raise argparse.ArgumentTypeError("must be an amount in US dollars, more than 0")
    return value


def main(argv: list[str], exam: tuple[Store, list[Question]] | None = None, ways: dict[str, Prompt] = WAYS,
         out: Path = OUT, open_url: Callable = mistral.open_url) -> None:
    parser = argparse.ArgumentParser(
        prog="python -m tieout.study", formatter_class=argparse.RawDescriptionHelpFormatter,
        description="Asks four Mistral models the 500 questions of the exam, in two ways, and records every reply.\n"
                    "Without options it shows what that would cost and sends nothing.\n\n"
                    "It needs your key in the environment variable MISTRAL_API_KEY, and it spends your money.\n"
                    f"Start with --limit: it asks {FIRST} questions and stops. Then add --rest for the others.\n"
                    "After a stop, the same command continues and asks nothing twice.")
    parser.add_argument("--limit", type=dollars, metavar="DOLLARS",
                        help="the most the whole study may cost, earlier runs included. Nothing is sent without it")
    parser.add_argument("--rest", action="store_true", help=f"go on after the first {FIRST} questions")
    parser.add_argument("--report", action="store_true", help="show the results so far. Sends nothing")
    args = parser.parse_args(argv)
    if args.report and (args.limit or args.rest):
        parser.error("--report sends nothing, so it goes alone")
    if args.rest and not args.limit:
        parser.error("--rest needs a spending limit: --limit DOLLARS")
    store = exam[0] if exam else Store.load()
    questions = exam[1] if exam else build(store)
    held = None
    try:
        if args.limit:
            held = lock(out / "study" / "run.lock")
        _main(args, Study(store, questions, ways, out / "study"), out / "study.md", open_url)
    except (Stop, OSError, ValueError) as e:
        sys.exit(f"Stopped: {e}")
    except KeyboardInterrupt:  # before the first request; later ones end in `_main`
        sys.exit("Stopped: you pressed Ctrl-C")
    finally:
        if held:
            held.close()


def _say(text: str) -> None:
    print(text + "\n", end="", flush=True)  # in one piece, because several threads print


def _main(args: argparse.Namespace, study: Study, report: Path, open_url: Callable) -> None:
    command, first = "uv run python -m tieout.study", len(study.first)
    stopped = None
    if not args.report:
        budget = Budget(study.folder / "spending.jsonl", args.limit or 0.0, study.recorded_cost())
        _say(prices() + "\n" + study.plan(budget) + "\n")
        if not args.limit:
            return _say(f"Nothing was sent. To ask the first {first} questions: {command} --limit DOLLARS")
        if args.rest and study.first_left():
            raise Stop(f"the first {first} questions come before the rest. Run it without --rest")
        asked = study.order if args.rest else study.first
        if any(study.left(part, asked) for part in study.parts):
            if budget.total + sum(study.expected(part, study.left(part, asked)) for part in study.parts) > args.limit:
                _say("If it costs what is expected, it will stop at the limit before the end. A higher limit can go on later.\n")
            for path in [budget.path, *(study.path(*part) for part in study.parts)]:
                mend(path)
            try:
                study.run(asked, budget, open_url, _say)
            except (Stop, ApiError, OSError) as e:
                stopped = str(e)
            except KeyboardInterrupt:
                stopped = "you pressed Ctrl-C"
            study.read()
    rows, _ = study.summary()
    done, everything = sum(len(r.rows) for r in study.recordings.values()), len(study.parts) * len(study.questions)
    _say("\n".join(["", f"{done:,} of {everything:,} replies recorded in {study.folder}:", "", *rows, ""]))
    if done == everything:
        report.write_text(study.report())
        _say(f"The study is complete. The full report is in {report}.")
    else:
        _say("The study is not complete, so these numbers are not a result yet.")
    if stopped:
        sys.exit(f"Stopped: {stopped}\nNothing recorded is lost. The same command continues from here.")
    if not args.report and not args.rest and done < everything:
        _say(study.plan(budget))
        _say(f"\nIf many replies are unreadable, find out why before going on: each line in {study.folder} has the text.\n"
             f"To ask the rest: {command} --limit DOLLARS --rest")


if __name__ == "__main__":
    main(sys.argv[1:])
