# Política de seguridad

🇬🇧 [English](SECURITY.md) · 🇪🇸 **Español**

Kernice cambia ajustes del sistema, y una parte lo hace como administrador. La primera regla del proyecto es no dañar nunca el
PC de nadie: ante la duda, gana la opción más segura.

## Informar de un problema

Por favor, **no abras una incidencia pública** para una vulnerabilidad. Usa el botón *Report a vulnerability* de GitHub
(Security → Advisories) en este repositorio. Cuenta qué hiciste, qué pasó y, si puedes, una prueba de concepto. Los arreglos de
los problemas confirmados van primero, antes que cualquier novedad.

## Qué puede intentar alguien y qué se lo impide

| Quién | Qué quiere | Qué se lo impide |
|---|---|---|
| Una web que visitas | Dar órdenes a Kernice | Solo escucha en `127.0.0.1`, en un puerto al azar; se comprueban `Host` y `Origin`; cada llamada lleva una clave al azar; la dirección de la ventana lleva una llave que sirve una sola vez; sin CORS |
| Otro programa o usuario del PC | Usar la ventana abierta | Sin la clave no se contesta, y la clave no aparece en la lista de procesos |
| Otro programa de tu usuario | Que el administrador haga algo por él | La parte de administrador solo entiende acciones con nombre, vuelve a comprobar cada dato, no se fía de rutas ni variables del usuario y corre desde una carpeta en la que solo escribe el administrador |
| Un nombre de archivo, programa o aparato malicioso | Colar órdenes o páginas | Ninguna orden se escribe como texto de consola; en PowerShell los datos van en variables, nunca pegados; la página solo escribe texto y su CSP es estricta (`script-src 'self'`) |
| Un enlace que apunta fuera | Que se borre o se cambie otra cosa | Al borrar y al descomprimir nunca se sigue un enlace, y nada sale de su carpeta |
| Una descarga manipulada | Colar un programa o un driver | Solo HTTPS; en Windows se comprueba la firma digital, en Linux los firma la distribución; si no coincide, se borra |

## Reglas de diseño

- **Todo cambio se apunta antes de hacerse**, con el valor que había, y se puede deshacer. Si el cuaderno de cambios no se puede
  escribir o está roto, no se cambia nada.
- **Lo que otro programa cambió después no se pisa** al deshacer.
- Nunca se apagan Windows Update, Microsoft Defender, el cortafuegos ni los servicios que Microsoft pide no apagar.
- No hay ninguna puerta para ejecutar una orden cualquiera: la ventana solo manda el nombre de una acción y sus datos.
- **Nada se queda corriendo** para lo automático: despierta el programador de tareas del propio sistema. El icono junto al reloj
  es lo único que se queda, no tiene permisos y se puede quitar.
- Un disco que se está rompiendo no se repara: primero, la copia.
- Quitar un programa guarda sus restos 30 días antes de borrarlos. Las carpetas del sistema no se tocan aunque un programa las
  señale como suyas.
- La **zona segura** usa lo que cada sistema trae para aislar: espacios de nombres de Linux (bubblewrap), AppContainer o Windows
  Sandbox, y `sandbox-exec` en macOS. Si no puede cerrarse, no abre nada. No protege de un fallo del propio núcleo del sistema.
- Kernice **no intenta esconderse de los antivirus**. Su código es público, no va ofuscado y se mira con Microsoft Defender y
  ClamAV antes de publicarse.

## Versiones con arreglos

Los arreglos de seguridad salen en la última versión. Cada archivo publicado lleva su huella en `SHA256SUMS`.
