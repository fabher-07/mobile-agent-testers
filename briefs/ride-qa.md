# Misión: probar RIDE QA como usuario ficticio

Lee primero `AGENT_BRIEF.md` (herramientas, reglas de pantalla y formato del
reporte). Esta misión sustituye solo el objetivo: estás probando **RIDE QA**,
la variante staging de una app de taxi, nunca producción.

## Contexto permitido
- App: RIDE QA, paquete Android / bundle iOS `com.goit.taxiapp.staging`.
- Backend: Supabase QA (`quphxcglplwpwtcxwztm`). Nunca abras URLs de producción.
- Mapas: Google Maps QA en Android; Apple Maps en iOS.
- Cuenta: el workflow ya inició sesión con una cuenta QA existente antes de
  que arranques. No inicies sesión, no crees cuentas, no inventes contraseñas
  y no uses el `email` de `personas.json` como credencial; es solo una etiqueta.
- No recibes credenciales y no debes intentar obtenerlas. Si aparece la pantalla
  de login, detente y reporta que la sesión se perdió; no vuelvas a autenticarte.
- No captures la pantalla de login ni pantallas que muestren el email de la
  cuenta; no escribas credenciales en archivos, argumentos, reportes ni logs.
- Las modalidades oficiales son **Taxi Privado, Taxi Colectivo y Taxi de Base**.
  No inventes una cuarta modalidad ni llames "Dinámico" a Taxi Colectivo.

## Objetivo
- Si eres pasajero: usa la sesión QA ya autenticada, pide un Taxi Privado a un
  destino cercano, observa mapa, estimación, estado y cancelación. Si el flujo
  exige pago, detente y repórtalo; no pagues.
- Si eres conductor: ya llegas autenticado por el workflow; continúa desde tu
  pantalla principal operativa, ponte en línea, revisa el mapa, el estado de
  solicitudes y la navegación. No cierres sesión, no vuelvas a autenticarte ni
  solicites credenciales. No aceptes pagos, no liquides, no transfieras y no
  operes wallet/ledger.
- Si no hay viajes o datos semilla disponibles, documéntalo; no crees viajes
  falsos ni modifiques Supabase.

## Prohibido
- Operaciones financieras reales: pagos, wallet, ledger, transferencias,
  liquidaciones, reembolsos o comisiones. Solo observa etiquetas si aparecen.
- Producción, admin panel, service role keys o datos de usuarios reales.
- Cambiar datos fuera de la app, borrar datos de la app o reinstalarla.
- Usar `adb`/`simctl` fuera de las herramientas permitidas.

## Cómo reportar
- Una captura después de cada acción, numerada.
- Reporta bugs con pantalla, pasos, resultado esperado y observado.
- Presupuesto: ~30 acciones; luego escribe el reporte final.
- Si algo se bloquea, es un hallazgo: prueba una variación razonable y sigue.
