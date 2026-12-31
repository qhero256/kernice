**Kernice 1.0.1** · [how to install it and what it does](https://github.com/qhero256/kernice#readme)

🇬🇧 **English**

Makes your PC fast, repairs it and looks after it, in plain words, on Windows 10/11, Linux and macOS. Every change is written down and one
button leaves the PC as it was.

| Your system | File |
|---|---|
| Windows 10 and 11 | `Kernice-1.0.1-setup.exe` |
| macOS 11 or later | `Kernice-1.0.1.pkg` |
| Ubuntu, Linux Mint, Debian | `kernice_1.0.1_all.deb` |
| Fedora, AlmaLinux, openSUSE | the `.rpm` file |
| Arch and any other Linux | `kernice-1.0.1-linux.tar.gz` |

**New in this version**

- **One line to uninstall it**, on each system, as if it had never been there. It works even if Kernice is broken.
- **Linux with very little memory:** the squeezed part of the memory is now worked out at each start, so it is right also after you add or
  take out memory. A Debian without a desktop and without a reserve on the disk now works from 128 MB (it needed 192 without Kernice).
- **Linux with a reserve on the disk:** in 1.0.0, a PC with very little memory could hold fewer programs with Kernice than without it. Not any
  more: in our tests it now holds as many or more, and each new version is checked for it before it comes out.
- **If the power goes out** in the middle of a job or of a game, everything is put right the next time. In 1.0.0, if it went out just while
  Kernice was putting your settings back, one of them could stay changed. Not any more.
- **Two leftovers in the Windows registry:** in accounts that had never had a taskbar, an empty folder; and where restore points had never been
  set up, a note of Windows saying they are off. Neither did any harm, and neither is left now.
- **The clock** is set right after a dead battery on the board even without internet (after 9 hours turned off it was about 1 hour out at
  most in our tests, and it is corrected when the internet comes back). On Windows, also after hibernating or after its “fast startup”.
- **Batteries** that forget their charge limit are told again. On Windows, wear, charge cycles and watts are now shown too.
- **Wi-Fi:** the signal is now shown for new cards and for PCs with two.
- **Disks:** a new kind of disk (NVMe) that is dying now appears in *Repair* on Windows and Linux, and one that is only hot is no longer taken for dying.
- **Drivers on Windows:** if you undo one and the part is left with none, it is offered again as missing. When a change needs a restart to go back,
  Kernice says so.
- **Drivers on Linux:** the graphics card also gets its driver when the PC has updates waiting, a missing Wi-Fi file is found in its right
  package, and what is needed is downloaded before anything is touched.
- **Mouse with the keys on Windows:** it works with *Num Lock* on and off.
- **Mac with little memory:** the automatic part waits while macOS is already making room. It could slow down opening an app.
- **Fake SSDs:** the check first only reads. If the disk lies about its size, nothing is written on it.

Windows and Mac warn you the first time you open the downloaded file, because Kernice does not have a paid signature. The
[README](https://github.com/qhero256/kernice#readme) says what to press, and gives one line that installs it from the console instead. `SHA256SUMS` is for checking that a file is the original one.

🇪🇸 **Español**

Pone rápido tu PC, lo repara y lo cuida, con palabras sencillas, en Windows 10/11, Linux y macOS. Cada cambio queda apuntado y un botón deja
el PC como estaba. El archivo de cada sistema es el de la tabla de arriba.

**Lo nuevo de esta versión**

- **Una línea para desinstalarlo**, en cada sistema, como si nunca hubiera estado. Funciona aunque Kernice esté roto.
- **Linux con muy poca memoria:** la parte de la memoria que se comprime se calcula ahora en cada arranque, así que acierta también después de
  poner o quitar memoria. Un Debian sin escritorio y sin reserva en el disco funciona ahora desde 128 MB (sin Kernice necesitaba 192).
- **Linux con reserva en el disco:** en la 1.0.0, en un equipo con muy poca memoria podían caber menos programas con Kernice que sin él. Ya no:
  en nuestras pruebas caben los mismos o más, y se comprueba antes de publicar cada versión.
- **Si se va la luz** en mitad de un trabajo o de un juego, todo se arregla la próxima vez. En la 1.0.0, si se iba justo mientras Kernice
  devolvía tus ajustes, alguno podía quedarse cambiado. Ya no.
- **Dos restos en el registro de Windows:** en cuentas que nunca habían tenido barra de tareas, una carpeta vacía; y donde los puntos de
  restauración no se habían configurado nunca, una nota de Windows que dice que están apagados. No hacían daño, y ya no quedan.
- **La hora** se corrige tras gastarse la pila de la placa incluso sin internet (tras 9 horas apagado se desvió 1 hora más o menos, como
  mucho, en nuestras pruebas, y se corrige del todo cuando vuelve internet). En Windows, también tras hibernar o con su «inicio rápido».
- **Las baterías** que olvidan su límite de carga lo reciben otra vez. En Windows ya se ven también el desgaste, los ciclos y los vatios.
- **Wifi:** ya se ve la señal en tarjetas nuevas y en equipos con dos.
- **Discos:** uno de los nuevos (NVMe) que se está muriendo ya sale en *Reparar* en Windows y en Linux, y uno que solo está caliente ya no se da
  por moribundo.
- **Drivers en Windows:** si deshaces uno y la pieza se queda sin ninguno, vuelve a salir como pendiente. Cuando un cambio necesita reiniciar para
  volver atrás, Kernice lo dice.
- **Drivers en Linux:** la tarjeta gráfica recibe su driver también cuando el PC tiene actualizaciones pendientes, el archivo que le falte a la
  wifi se busca en su paquete correcto, y todo se descarga antes de tocar nada.
- **Ratón con las teclas en Windows:** funciona con *Bloq Num* encendido y apagado.
- **Mac con poca memoria:** lo automático espera mientras macOS ya está haciendo sitio. Antes podía retrasar la apertura de un programa.
- **SSD falsas:** la comprobación primero solo lee. Si el disco miente sobre su tamaño, no se escribe nada en él.

Windows y Mac avisan la primera vez que abres el archivo descargado, porque Kernice no tiene una firma de pago. El
[README en español](https://github.com/qhero256/kernice/blob/main/README.es.md) dice qué pulsar, y trae una línea que lo instala desde la consola. `SHA256SUMS` sirve para comprobar que un archivo es el original.
