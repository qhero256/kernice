<div align="center">

### [🇬🇧 English](README.md) &nbsp;·&nbsp; 🇪🇸 Español


<img src="ui/kernice.svg" width="110" alt="Logo de Kernice">

# Kernice

### Tu PC, rápido otra vez. Un botón, palabras sencillas y vuelta atrás.

Liberar memoria · juegos · drivers · pantallazos azules · reparaciones · desinstalar · discos · internet · protección · archivos

Hecho por **Qhero** · [qhero.net](https://qhero.net) · [Aviso legal](LEGAL.es.md)

[![Licencia: GPL-3.0](https://img.shields.io/badge/licencia-GPL--3.0-2ed573.svg)](LICENSE)
![Dependencias: ninguna](https://img.shields.io/badge/dependencias-ninguna-2ed573.svg)
![Windows 10 y 11](https://img.shields.io/badge/Windows-10%20%7C%2011-0a6ebd.svg)
![Linux](https://img.shields.io/badge/Linux-cualquier%20distro-f5a524.svg)
![macOS](https://img.shields.io/badge/macOS-11%2B-8892a0.svg)


<img src="docs/img/home-es.png" width="860" alt="Inicio de Kernice: qué está usando la memoria, el botón Optimizar y una lista de problemas de cada día para elegir">

</div>

---

## 🤔 ¿Qué es Kernice?

Un PC se pone lento, se llena y empieza a fallar, y arreglarlo pide diez programas distintos que nadie explica. **Kernice lo hace
todo desde una sola ventana**, y dice qué es cada cosa con palabras que entiende cualquiera.

1. Pulsas **Optimizar**, o eliges lo que pasa: «Va lento», «Creo que tengo un virus», «No queda espacio»…
2. Kernice mira, explica lo que ha encontrado y propone cómo arreglarlo.
3. Tú decides. **Todo lo que cambia queda apuntado**, y un botón deja tu PC como estaba.

Es gratis, sin anuncios, sin cuenta y sin estadísticas, y está en 12 idiomas.

## 📥 Instalar (1 minuto)

### ⚡ Opción 1: una orden

**Windows 10 u 11.** Clic derecho en el botón de Inicio, abre **Terminal** (o **PowerShell**), pega esta línea y pulsa <kbd>Intro</kbd>:

```powershell
irm https://raw.githubusercontent.com/qhero256/kernice/main/install.ps1 | iex
```

**Linux o Mac.** Abre una terminal, pega esta línea y pulsa <kbd>Intro</kbd>:

```bash
curl -fsSL https://raw.githubusercontent.com/qhero256/kernice/main/install.sh | sh
```

El sistema te pide permiso o tu contraseña una vez. Después busca **Kernice** en tu menú. 🎉 La misma línea, otra vez, trae la
versión más nueva.

> [!TIP]
> ¿Te gusta leer un script antes de usarlo? Abre [install.ps1](install.ps1) o [install.sh](install.sh). Descargan el paquete de esta
> página, comprueban que es el original (SHA-256) y lo instalan. No hacen nada más.

### 📦 Opción 2: descargar el archivo

Abre [**⬇ Descargas**](../../releases/latest) y coge el de tu sistema:

| Tu sistema | Archivo | Cómo se instala |
|---|---|---|
| 🪟 Windows 10 y 11 | `Kernice-…-setup.exe` | Doble clic |
| 🍎 macOS 11 o posterior | `Kernice-….pkg` | Doble clic |
| 🐧 Ubuntu, Linux Mint, Debian | `kernice_…_all.deb` | Doble clic, o `sudo apt install ./kernice_*.deb` |
| 🐧 Fedora, AlmaLinux, openSUSE | `kernice-….rpm` | Doble clic, o `sudo dnf install ./kernice-*.rpm` |
| 🐧 Arch y cualquier otra | `kernice-…-linux.tar.gz` | Descomprímelo y ejecuta `sh install.sh` en su carpeta |

> [!NOTE]
> **Si descargas el archivo, Windows o Mac te avisan la primera vez.** Kernice todavía no tiene una firma de pago, y los dos sistemas
> avisan de lo que llega por el navegador sin ella. **Con la orden de la opción 1 ese aviso no sale:** el archivo se comprueba por ti y
> Windows solo hace la pregunta de siempre, si le das permiso (pone «editor desconocido»).
>
> Para seguir con el archivo descargado:
> - **Windows:** *Más información* → *Ejecutar de todas formas*.
> - **Mac:** cierra el aviso y ve a *Ajustes del Sistema* → *Privacidad y seguridad* → *Abrir igualmente*.

## 🗑️ Desinstalar (como si nunca hubiera estado)

Primero Kernice devuelve todo lo que cambió, y después se va con todo lo que trajo. Una sola línea lo hace todo:

**Windows 10 u 11.** En **Terminal** (o **PowerShell**):

```powershell
irm https://raw.githubusercontent.com/qhero256/kernice/main/uninstall.ps1 | iex
```

**Linux o Mac.** En una terminal:

```bash
curl -fsSL https://raw.githubusercontent.com/qhero256/kernice/main/uninstall.sh | sh
```

También sirven si Kernice está roto y no abre. Y hay otras formas:

| Cómo | Dónde |
|---|---|
| **Con el ratón**, en cualquier sistema | En Kernice: *Automático* → *Volver atrás* → *Desinstalar Kernice* |
| **Con el ratón**, sin abrirlo | *Configuración → Aplicaciones* en Windows, o el centro de software en Linux |
| **Con su propia orden** | `kernice uninstall` |
| **Quitarlo y quedarte con las mejoras** | `kernice uninstall --keep` |

Lo que pediste como trabajo terminado se queda hecho: los drivers instalados, las reparaciones y los programas o archivos que borraste.
¿Quieres devolver también los drivers y las reparaciones? Pulsa antes *Dejar mi PC como estaba*.

## 🖱️ Cómo se usa

| Si quieres… | Ve a |
|---|---|
| Que el PC vaya más rápido | **Inicio** → *Optimizar* |
| Saber qué le pasa | **Inicio** → elige el problema, o escríbelo en el buscador de arriba: «se reinicia solo» |
| Jugar con toda la potencia | **Acelerar** → *Juegos* → *Jugar* |
| Entender un pantallazo azul | **Reparar** → *Fallos y pantallazos* |
| Quitar un programa del todo | **Limpiar** → *Desinstalar programas* |
| Recuperar una foto que borraste | **Archivos** → *Recuperar lo borrado*. Antes, deja de usar ese disco |
| Deshacerlo todo | **Automático** → *Volver atrás* → *Dejar mi PC como estaba* |

<img src="docs/img/faults-es.png" width="860" alt="Un pantallazo azul explicado: qué es, qué suele causarlo, qué hacer y un botón para buscar el driver">

La **Guía**, al final del menú, responde las dudas de siempre.

## ↩️ Volver atrás

<img src="docs/img/back-es.png" width="860" alt="Volver atrás: la lista de lo que Kernice ha cambiado, cada cosa con su botón Devolver, y el botón que deja el PC como estaba">

Antes de tocar nada, Kernice apunta cómo estaba. En **Automático → Volver atrás** devuelves una sola cosa o todas. Lo que se quita al
desinstalar un programa se guarda 30 días, por si echas algo de menos.

Hay cosas que ningún programa puede devolver, y Kernice lo dice antes de hacerlas: la memoria ya liberada, la caché ya borrada, los
archivos que destruiste a propósito o una reparación que Windows hace en sus propios archivos.

## ✨ Qué lleva dentro

| | Módulo | Qué hace |
|---|---|---|
| ⚡ | **Acelerar** | Libera memoria sin cerrar nada · lo que arranca con el PC · lectura, ahorro o máxima potencia · juegos · cada ajuste con su interruptor · lo que Windows trajo y nadie pidió |
| 💻 | **Mi PC** | Temperaturas, ventiladores, discos y red, en vivo · la batería y cómo hacer que dure · qué memoria y disco admite y qué comprar primero · la hora correcta aunque la pila esté gastada · si tu SSD es de verdad |
| 🔧 | **Reparar** | Qué pieza está averiada · pantallazos y reinicios raros, explicados · sonido, impresora, Bluetooth, cámara… · salud y reparación de discos · drivers, también de aparatos viejos · el sistema como nuevo |
| 🌐 | **Internet y seguridad** | Por qué va lento internet y cómo mejorarlo · velocidad · quién está en tu red · internet sí o no para cada programa · virus, espías y puertas abiertas · una zona segura para lo que no te fías |
| 🧹 | **Limpiar** | Espacio · desinstalar sin dejar restos · restos de programas viejos · archivos que no se dejan borrar |
| 📄 | **Archivos** | Recuperar borrados · arreglar Word, Excel, fotos, música, vídeos, PDF y ZIP rotos · hacerlos más pequeños · destruirlos para siempre |
| ⏰ | **Automático** | Tus propias reglas («cuando quede poca memoria, libérala») · apagar solo · volver atrás |

<details>
<summary><b>📸 Ver más pantallas</b></summary>

<img src="docs/img/state-es.png" width="860" alt="Cómo está ahora: procesador, memoria, temperatura, discos y red, en vivo">

<img src="docs/img/apps-es.png" width="860" alt="Desinstalar programas: para qué sirve cada uno y si lo vas a echar de menos">

<img src="docs/img/guard-es.png" width="860" alt="Protección: buscar virus, puertas abiertas a la red y lo que está bien">

<img src="docs/img/undelete-es.png" width="860" alt="Recuperar lo borrado: elige el disco y lo que buscas">

<img src="docs/img/auto-es.png" width="860" alt="Lo que hace solo: reglas que entiende cualquiera, cada una con su interruptor">

Las capturas llevan datos de ejemplo.
</details>

## 📏 Medido, no prometido

Estas cifras salen de pruebas de verdad en los equipos de GitHub. Tu PC dará otras.

| Qué | Antes | Después |
|---|---|---|
| **Linux sin escritorio con 256 MB de memoria:** programas de 20 MB abiertos a la vez y respondiendo todos | 5 | **12** |
| **Lo mismo con 192 MB** | 2 | **7** |
| **Lo mismo con 128 MB** | 0 | **2** |
| **Con 256 MB y 1 GB de reserva en un disco lento, como los que giran** | 12 | **16** |
| **Windows 11 con 16 GB:** memoria en uso, justo después de *Optimizar* | 3,40 GB | **2,06 GB** |
| **Windows 11 con 4 GB:** memoria en uso tras reiniciar, sin nada abierto (al devolverlo todo, 1788 MB otra vez) | 1785 MB | **1578 MB** |
| **Windows Server 2025 con 16 GB:** justo después de *Optimizar* | 2,81 GB | **1,50 GB** |
| **Ubuntu 24.04 con un programa de 1,5 GB abierto:** memoria en uso | 2,66 GB | **1,99 GB** |

- **Kernice casi no gasta:** de 10 a 14 MB con su ventana abierta en Linux, de 15 a 23 MB en Windows y de 12 a 17 MB en Mac, más el
  navegador que dibuja la ventana. Al cerrarla no queda nada funcionando, salvo el icono junto al reloj, si lo quieres (4 MB en Linux, 9 MB
  en Windows y de 9 a 14 MB en Mac).
- **Volver atrás es rápido:** entre 3 y 8 segundos para devolverlo todo.
- **Cómo se prueba:** en Windows 11, Windows Server 2022 y 2025, macOS 15 (con chip Intel y Apple) y seis distribuciones de Linux
  (Ubuntu, Debian, Fedora, AlmaLinux, Arch y openSUSE), un programa instala Kernice, lo cambia todo, pulsa *Dejar mi PC como estaba*,
  compara el sistema con cómo era antes y desinstala. Si algo no vuelve, la prueba falla. Se puede ver en [Actions](../../actions).

Parte de la memoria liberada se vuelve a llenar según usas tus programas: es normal, para eso está.

## 🧠 Con cuánta memoria va todo

Le fuimos quitando memoria a cada equipo, con Kernice al máximo, hasta que algo dejó de ir bien. «Ir bien» es esto: el sistema arranca, ocho
programas se abren a la vez, cada uno enseña su ventana en menos de un minuto y responde, y ninguno se cierra solo.

| Sistema | Va todo desde | En uso, sin nada abierto | En uso, con los ocho abiertos |
|---|---|---|---|
| Windows 10 | **1,5 GB** | 721 MB | 1243 MB |
| Windows 11 | **1,5 GB** | 1078 MB | 1281 MB |
| Mac con chip Apple | **2 GB** | 1706 MB | 1738 MB |
| Mac con chip Intel | **3 GB** | 2188 MB | 2438 MB |
| Linux con escritorio (Debian 13, LXQt) | **384 MB** | 185 MB | 281 MB |
| Debian sin escritorio (dos programas de 20 MB) | **128 MB** | 68 MB | – |

- **En Windows y en Mac, Kernice no baja ese mínimo:** sin él es prácticamente el mismo.
- **En Linux sí lo baja, si el equipo no tiene reserva en el disco:** con escritorio, de 1 GB a 384 MB; sin escritorio, de 192 a 128 MB. Con 1 GB
  de reserva en el disco (un SSD), el de escritorio llega a 384 MB también sin Kernice, y los programas se abren igual de rápido con él que sin él.
- **Con 384 MB, ese escritorio de Linux va al límite:** en 8 de 48 arranques no se abrió su gestor de archivos. Pasó con Kernice y sin él.
- **Con 1 GB,** Windows abre todo, pero LibreOffice tarda más de un minuto. **Con 512 MB** arranca y casi no sirve.
- **En Windows 10 no damos una cifra de ahorro:** entre un arranque y otro, lo que usa cambia él solo hasta 500 MB. Lo que sí se ve es que sus
  servicios pasan de 150 a 95 MB.
- **Con 50 MB** no arranca un Debian de hoy: por debajo de 128 MB, el propio Linux se queda sin sitio.

**Lo que gasta cada programa** él solo, recién abierto y en un equipo de 4 GB:

| Programa | Windows 10 | Windows 11 | Mac con chip Apple | Mac con chip Intel | Linux |
|---|---|---|---|---|---|
| Bloc de notas · TextEdit · FeatherPad | 1 MB | 9 MB | 45 MB | 28 MB | 13 MB |
| Calculadora | 18 MB | 27 MB | 33 MB | 28 MB | 46 MB |
| Paint · Vista Previa · LXImage | 6 MB | 11 MB | 71 MB | 54 MB | 22 MB |
| Edge · Safari · Chromium | 50 MB | 65 MB | 142 MB | 132 MB | 413 MB |
| Firefox | 228 MB | 241 MB | 697 MB | 536 MB | 478 MB |
| LibreOffice Writer | 104 MB | 114 MB | 85 MB | 80 MB | 185 MB |

Es una medida por tamaño, en equipos virtuales, con un disco tan rápido como un SSD normal y Windows sin internet. En los Mac no se quita la
memoria: se ocupa, sin reiniciar. Cada sistema cuenta la memoria a su manera, así que compara dentro de una columna, no entre columnas.

## ✅ Lo que puede y ❌ lo que no

**⚠️ Puede, con límites:**

- **256 MB de memoria:** en Linux sin escritorio, sí (cifras de arriba). Windows 10 y 11 no funcionan con tan poca, con ningún programa:
  necesitan 1,5 GB para ir bien.
- **Protección:** Kernice no sustituye a tu antivirus. Trabaja con el que ya trae tu sistema y añade lo que ese no mira.
- **Hacer archivos más pequeños:** depende de lo que haya dentro. Una carpeta llena de cosas repetidas encoge mucho; una película o
  un juego ya comprimido, casi nada. Nadie puede convertir cualquier juego de 3 GB en 3 MB.
- **Recuperar borrados:** encuentra aquello sobre lo que no se ha escrito nada. En un SSD, lo borrado suele perderse en minutos.
- **Destruir archivos:** en un SSD ningún programa puede estar seguro del todo, porque es el disco quien decide dónde escribe.
- **Zona segura:** el programa no ve tus archivos. Si le das internet, puede llegar a la red de tu casa.
- **Quién está en tu red:** dice qué aparato es, no qué persona. Para echar a alguien, cambia la contraseña en el router.
- **Mac:** Apple no deja que una app corte el internet de otra, ni trabajar antes de que arranque el sistema. Su memoria
  ya está bien llevada: con seis programas abiertos, *Liberar memoria* devolvió entre 0 y 510 MB en nuestras pruebas.

**❌ No puede, o no quiere:**

- Revivir un píxel negro o una pieza rota. Te dice cuál es.
- Reparar un disco que se está muriendo. Primero te pide copiar tus archivos, porque repararlo podría rematarlo.
- Apagar Windows Update, el antivirus o el cortafuegos para ganar velocidad.
- Reiniciar periodos de prueba o saltarse licencias. No es legal.

**🧪 Probado en equipos virtuales con piezas emuladas, y todavía no con las de verdad:** baterías gastadas, SSD falsas, discos que se mueren,
cortes de luz, la pila de la placa gastada, instalar drivers y el trabajo antes de que arranque el sistema.

**🧪 Hecho, pero todavía sin probar:** el límite de carga de cada marca de portátil, los píxeles atascados, ordenar un disco de los que giran,
Bluetooth, cámaras e impresoras de verdad, un juego comercial, reinstalar Windows entero y el *Control inteligente de aplicaciones* de
Windows 11. Si pruebas algo de esto, cuéntalo en un [*Issue*](../../issues).

## ❓ Preguntas

<details>
<summary><b>¿Puede estropear mi PC?</b></summary>

Está hecho para que no: apunta cada cambio antes de hacerlo, se niega cuando algo no cuadra, no toca lo que Microsoft, Apple o tu
distribución piden no tocar, y se prueba cambiándolo todo y devolviéndolo. Aun así, ningún programa puede prometer que nunca fallará.
**Guarda una copia de lo que te importe.**
</details>

<details>
<summary><b>¿Manda mis datos a algún sitio?</b></summary>

No. No hay cuenta, anuncios ni estadísticas. Solo usa internet para lo que tú pides o lo que dice una de tus reglas:

- **Drivers y piezas que faltan:** Windows Update, el catálogo de Microsoft (`catalog.update.microsoft.com`, `download.microsoft.com`) o
  los repositorios de tu distribución.
- **Velocidad y conexión:** `speed.cloudflare.com`, `proof.ovh.net`, `connectivitycheck.gstatic.com` y páginas conocidas, como
  Wikipedia, para ver si responden.
- **La hora exacta:** los relojes de Microsoft, Apple, Google, Cloudflare y `pool.ntp.org`.
- **Requisitos de un juego:** `store.steampowered.com`.
- **Una versión nueva de Kernice:** `api.github.com`, solo cuando pulsas el botón.
</details>

<details>
<summary><b>¿Por qué se abre en el navegador?</b></summary>

La ventana la dibuja el navegador que ya tienes, para que Kernice no tenga que traer uno propio de 200 MB. No es una página de
internet: solo existe dentro de tu PC (`127.0.0.1`), con una clave que cambia cada vez, y nadie puede entrar desde fuera.
</details>

<details>
<summary><b>Mi PC tiene muy poca memoria y la ventana va lenta</b></summary>

Escribe `kernice menu` en una terminal: es lo mismo, sin ventana. Con menos de 700 MB de memoria se abre así solo.
</details>

<details>
<summary><b>¿Quién ha revisado las traducciones?</b></summary>

El inglés y el español son los originales. Los otros diez idiomas (portugués, francés, italiano, alemán, ruso, árabe, hindi, japonés,
coreano y chino) los tradujo una inteligencia artificial y todavía no los ha repasado nadie que los hable de nacimiento. Si algo suena
raro, cuéntalo en un [*Issue*](../../issues): cada idioma es un solo archivo de [`ui/lang`](ui/lang).
</details>

## ⌨️ Consola

Todo lo de la ventana se puede hacer también escribiendo. `kernice help` enseña la lista completa.

```bash
kernice status              # cómo está este PC
kernice boost               # optimizarlo todo (--max lo exprime al máximo)
kernice auto on             # que lo mantenga solo (off lo apaga)
kernice squeeze             # liberar memoria
kernice repair              # ver fallos y reparar
kernice remove <programa>   # desinstalarlo sin dejar restos
kernice restore             # dejar el PC como estaba
```

Añade `--yes` para que no pregunte y `--json` para que la respuesta la lea otro programa.

## ❤️ Apoyar Kernice

Kernice es gratis. Si salvó tu PC, puedes [hacer una donación](https://www.paypal.com/donate/?hosted_button_id=JKCLBWLEKAQ88) o darle una ⭐
al proyecto.

¿Has encontrado un fallo? Abre un [*Issue*](../../issues). ¿Un problema de seguridad? Lee antes [SECURITY.es.md](SECURITY.es.md).

## 📜 Licencia

[GPL-3.0-or-later](LICENSE) con [términos adicionales](LEGAL.es.md): puedes usarlo, estudiarlo, compartirlo y cambiarlo, manteniendo el
crédito a **Qhero** ([qhero.net](https://qhero.net)). Sin garantía.
