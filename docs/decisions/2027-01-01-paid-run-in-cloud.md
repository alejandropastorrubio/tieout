# D1 (T34): paid run in the cloud

Status: pending
Date: 2027-01-01
Resolves: T34, the paid run

Quiero que Claude haga directamente la ejecución de pago en la nube, en la próxima ejecución programada. Cambio mi decisión anterior: la clave de Mistral estará disponible como secreto del entorno de Claude Code, nunca en el repositorio. Antes de gastar, Claude debe comparar los precios de `src/tieout/recording.py` con los precios actuales de Mistral y actualizarlos si difieren. Apruebo un gasto de hasta 80 $ para esta ejecución; si el coste estimado supera ese límite, Claude debe parar y preguntarme.
