# Proyecto: Asistente Tecnológico Inteligente

## Objetivo

Diseñar e implementar un asistente tecnológico inteligente capaz de interactuar con el usuario mediante voz, interpretar comandos, proporcionar información, gestionar recordatorios y comunicarse mediante una interfaz expresiva. El sistema deberá funcionar como un producto multiplataforma integrado por un dispositivo físico, una aplicación móvil y una aplicación de escritorio.

La solución deberá integrar los conocimientos adquiridos durante la formación en Ingeniería en Computación, considerando arquitectura de software, interacción humano-computadora, procesamiento de información, comunicaciones, desarrollo multiplataforma e integración hardware-software.

---

## Sección 1. Diseño y arquitectura — 15%

**Descripción:** Evalúa la estructura técnica del sistema, la organización de sus componentes y el diseño de la interacción e interfaces necesarias para integrar el dispositivo físico, la aplicación móvil y la aplicación de escritorio.

### 1.1 Arquitectura del sistema — 6%

**Descripción:** Que la solución cuente con una arquitectura modular claramente definida, donde puedan identificarse los componentes, responsabilidades, interfaces, almacenamiento, flujos de información y mecanismos de comunicación entre las distintas plataformas.

| Nivel | Criterio |
|:---:|---|
| **100%** | Existe una arquitectura claramente definida y modular que identifica componentes, responsabilidades, interfaces, flujo de información, almacenamiento y comunicación entre dispositivo físico, aplicación móvil y aplicación de escritorio. La implementación corresponde con la arquitectura presentada. |
| **75%** | La arquitectura contempla todos los componentes principales y su comunicación, pero existen módulos, interfaces o flujos parcialmente definidos o diferencias menores respecto de la implementación. |
| **50%** | Existe una arquitectura general funcional, pero presenta acoplamiento importante, responsabilidades poco definidas o componentes cuya integración no está claramente diseñada. |
| **25%** | Se presenta únicamente una organización básica de componentes, sin definir adecuadamente sus responsabilidades, comunicación o integración. |
| **0%** | No existe una arquitectura identificable o el sistema fue desarrollado como componentes aislados sin una estructura definida. |

### 1.2 Diseño de interacción — 5%

**Descripción:** Que se definan los estados mediante los cuales el asistente interactúa con el usuario y que estos proporcionen retroalimentación suficiente para comprender qué está haciendo el sistema en cada momento.

| Nivel | Criterio |
|:---:|---|
| **100%** | Se encuentran definidos los estados de interacción del asistente: espera, escucha, procesamiento, respuesta, ejecución, notificación y error. El usuario recibe retroalimentación clara del estado del sistema. |
| **75%** | Se contemplan los principales estados de interacción, pero algunos carecen de retroalimentación o presentan comportamientos inconsistentes. |
| **50%** | La interacción permite utilizar el asistente, pero únicamente algunos estados están claramente definidos. |
| **25%** | Existe interacción básica, pero el usuario no puede determinar claramente qué está haciendo el asistente. |
| **0%** | No existe un diseño identificable de interacción. |

### 1.3 Diseño de interfaces — 4%

**Descripción:** Que las interfaces del dispositivo físico, aplicación móvil y aplicación de escritorio sean coherentes entre sí y permitan acceder claramente a las funciones correspondientes a cada plataforma.

| Nivel | Criterio |
|:---:|---|
| **100%** | Las interfaces del dispositivo, aplicación móvil y escritorio presentan una identidad coherente, organización clara y permiten acceder adecuadamente a las funciones correspondientes a cada plataforma. |
| **75%** | Las tres interfaces están diseñadas y son utilizables, aunque presentan inconsistencias o problemas menores de organización. |
| **50%** | Las interfaces principales existen, pero alguna está incompleta o presenta problemas importantes de usabilidad. |
| **25%** | Solamente existe una interfaz básica o prototipos con funcionalidad limitada. |
| **0%** | No existe diseño funcional de interfaces. |

---

## Sección 2. Interacción por voz — 20%

**Descripción:** Evalúa la capacidad del asistente para recibir instrucciones habladas, reconocer la voz del usuario, interpretar la intención de sus solicitudes y manejar adecuadamente entradas incorrectas, incompletas o ambiguas.

### 2.1 Reconocimiento de voz — 7%

**Descripción:** Que el sistema pueda capturar y transformar el habla del usuario en información utilizable de manera consistente y con tolerancia a variaciones normales entre usuarios.

| Nivel | Criterio |
|:---:|---|
| **100%** | El sistema captura y reconoce correctamente la voz de diferentes usuarios, transformando el habla en información utilizable por el asistente. Funciona de manera consistente durante las pruebas establecidas y tolera variaciones normales de pronunciación, velocidad y volumen. |
| **75%** | Reconoce correctamente la mayoría de las expresiones habladas y puede ser utilizado por diferentes usuarios, aunque presenta errores ocasionales ante variaciones de pronunciación, velocidad o volumen. |
| **50%** | Reconoce las expresiones principales, pero requiere condiciones favorables o presenta errores frecuentes que obligan al usuario a repetir instrucciones. |
| **25%** | El reconocimiento funciona únicamente con determinadas palabras, frases, usuarios o bajo condiciones muy controladas. Requiere múltiples intentos para completar una interacción. |
| **0%** | El sistema no dispone de reconocimiento de voz funcional o la entrada de voz no puede utilizarse para interactuar con el asistente. |

### 2.2 Interpretación de comandos — 8%

**Descripción:** Que el asistente pueda identificar la intención de una solicitud y obtener los parámetros necesarios para ejecutarla sin depender exclusivamente de frases exactas previamente programadas.

| Nivel | Criterio |
|:---:|---|
| **100%** | El sistema identifica correctamente la intención de las solicitudes y extrae los parámetros necesarios para ejecutarlas. Una misma intención puede expresarse mediante diferentes construcciones lingüísticas sin depender de una frase exacta. |
| **75%** | Identifica correctamente las principales intenciones y admite diferentes formas de expresar una solicitud, aunque algunas variaciones o parámetros producen interpretaciones incorrectas. |
| **50%** | Reconoce las intenciones principales, pero depende de estructuras de frase relativamente específicas o presenta dificultades para extraer parámetros de las solicitudes. |
| **25%** | La ejecución depende de comandos o frases prácticamente exactas previamente definidas. Variaciones sencillas provocan que la solicitud no sea reconocida. |
| **0%** | No existe interpretación de comandos; la voz reconocida no se transforma en intenciones o acciones utilizables por el asistente. |

### 2.3 Manejo de entradas no reconocidas — 5%

**Descripción:** Que el sistema pueda identificar solicitudes desconocidas, ambiguas o incompletas y recuperar adecuadamente la interacción sin ejecutar acciones incorrectas.

| Nivel | Criterio |
|:---:|---|
| **100%** | Detecta solicitudes no reconocidas, incompletas o ambiguas, informa claramente al usuario y permite recuperar la interacción mediante repetición, aclaración o solicitud de información faltante, sin ejecutar acciones incorrectas. |
| **75%** | Detecta y maneja correctamente la mayoría de las entradas no reconocidas, aunque algunos casos no permiten recuperar adecuadamente la interacción. |
| **50%** | Detecta entradas incorrectas y evita ejecutar algunas acciones erróneas, pero generalmente responde con mensajes genéricos y ofrece mecanismos limitados de recuperación. |
| **25%** | Únicamente informa que el comando no fue reconocido o falla silenciosamente, obligando al usuario a iniciar nuevamente la interacción. |
| **0%** | Las entradas no reconocidas provocan acciones incorrectas, errores, bloqueos o comportamientos impredecibles. |

---

## Sección 3. Funciones del asistente — 20%

**Descripción:** Evalúa las capacidades funcionales que permiten al sistema comportarse como un asistente tecnológico y atender diferentes tipos de solicitudes del usuario.

### 3.1 Consultas básicas — 4%

**Descripción:** Que el asistente pueda responder mediante voz a consultas básicas establecidas para el proyecto, incluyendo como mínimo fecha y hora.

| Nivel | Criterio |
|:---:|---|
| **100%** | Responde correctamente mediante voz a todas las consultas básicas establecidas para el proyecto, incluyendo como mínimo fecha y hora, admitiendo diferentes formas de solicitar la información. |
| **75%** | Responde correctamente a las consultas establecidas, pero existen errores ocasionales en alguna consulta o forma alternativa de solicitarla. |
| **50%** | Responde correctamente únicamente a parte de las consultas establecidas o requiere formulaciones específicas para obtener la respuesta. |
| **25%** | Implementa una cantidad mínima de consultas y estas funcionan únicamente mediante comandos o frases específicas. |
| **0%** | No responde correctamente a las consultas básicas establecidas. |

### 3.2 Sistema de recordatorios — 8%

**Descripción:** Que el asistente pueda crear, almacenar, consultar, modificar, eliminar y ejecutar recordatorios definidos por el usuario mediante lenguaje natural.

| Nivel | Criterio |
|:---:|---|
| **100%** | Permite crear recordatorios mediante lenguaje natural indicando contenido, fecha y hora; almacenarlos persistentemente; consultarlos; modificarlos; eliminarlos y generar la notificación correspondiente en el momento programado. |
| **75%** | Permite crear, almacenar, consultar y ejecutar correctamente recordatorios, pero presenta limitaciones en su modificación, eliminación, interpretación de fechas/horas o alguna operación secundaria. |
| **50%** | Permite crear y ejecutar recordatorios, pero su administración es limitada; faltan operaciones como consulta, modificación o eliminación, o existen problemas de persistencia. |
| **25%** | Solo permite programar recordatorios básicos bajo formatos rígidos o estos presentan problemas importantes para almacenarse o ejecutarse en el momento correspondiente. |
| **0%** | No existe un sistema funcional de recordatorios. |

### 3.3 Respuesta a preguntas básicas — 5%

**Descripción:** Que el asistente pueda responder preguntas generales dentro del alcance establecido para el proyecto de forma comprensible y pertinente.

| Nivel | Criterio |
|:---:|---|
| **100%** | El asistente responde de manera comprensible y pertinente a preguntas generales dentro del alcance establecido, sin depender exclusivamente de respuestas asociadas a frases exactas. |
| **75%** | Responde correctamente la mayoría de las preguntas contempladas, aunque existen categorías o formulaciones que producen respuestas incorrectas o insuficientes. |
| **50%** | Responde un conjunto limitado de preguntas y presenta dependencia importante de formulaciones o categorías previamente definidas. |
| **25%** | Únicamente responde un conjunto mínimo de preguntas mediante asociaciones directas entre frases y respuestas predefinidas. |
| **0%** | No implementa funcionalidad para responder preguntas. |

### 3.4 Contexto de interacción — 3%

**Descripción:** Que el sistema pueda conservar información relevante durante una conversación y utilizarla posteriormente sin exigir al usuario repetir toda la información.

| Nivel | Criterio |
|:---:|---|
| **100%** | Mantiene información relevante durante una conversación y permite utilizarla en solicitudes posteriores, incluyendo referencias a elementos previamente mencionados sin necesidad de repetir toda la información. |
| **75%** | Mantiene correctamente el contexto en las interacciones principales, aunque pierde información en conversaciones más largas o determinadas situaciones. |
| **50%** | Conserva únicamente información inmediata de la interacción o permite continuidad en un conjunto limitado de funciones. |
| **25%** | Existe un mecanismo básico de contexto, pero funciona de manera inconsistente y normalmente requiere repetir información. |
| **0%** | Cada solicitud es completamente independiente y el sistema no conserva información de la interacción. |

---

## Sección 4. Interfaz expresiva — 10%

**Descripción:** Evalúa la capacidad del asistente para representar visualmente su estado y proporcionar retroalimentación comprensible durante la interacción.

### 4.1 Expresión visual — 5%

**Descripción:** Que el asistente disponga de elementos gráficos, animaciones o expresiones que permitan diferenciar visualmente sus principales estados de operación.

| Nivel | Criterio |
|:---:|---|
| **100%** | La interfaz representa mediante elementos gráficos, animaciones o expresiones claramente diferenciables los estados de espera, escucha, procesamiento, respuesta, notificación y error. |
| **75%** | Representa visualmente la mayoría de los estados del asistente, aunque alguno carece de una expresión específica o presenta poca diferenciación. |
| **50%** | Representa únicamente los estados principales, como espera, escucha y respuesta/procesamiento. |
| **25%** | Existe únicamente una animación, indicador o cambio visual básico para señalar actividad. |
| **0%** | El asistente no proporciona retroalimentación visual expresiva de su estado. |

### 4.2 Correspondencia expresión-estado — 3%

**Descripción:** Que la representación visual corresponda automáticamente con el estado real de funcionamiento del asistente y no sea únicamente un recurso decorativo.

| Nivel | Criterio |
|:---:|---|
| **100%** | Las expresiones cambian automáticamente y corresponden en todo momento con el estado real del asistente; escuchar, procesar, responder, notificar o fallar producen la representación correspondiente. |
| **75%** | La expresión corresponde con el estado real en la mayoría de las interacciones, aunque existen retrasos o inconsistencias ocasionales. |
| **50%** | Algunos estados están vinculados correctamente con la interfaz, mientras otros utilizan expresiones genéricas o incorrectas. |
| **25%** | Las expresiones son principalmente decorativas y presentan poca relación automática con el funcionamiento real del sistema. |
| **0%** | Las expresiones no guardan relación con el estado del asistente o deben activarse manualmente. |

### 4.3 Calidad de interacción — 2%

**Descripción:** Que la respuesta visual del sistema sea fluida, clara y permita comprender de forma natural el estado actual del asistente.

| Nivel | Criterio |
|:---:|---|
| **100%** | Las transiciones entre estados son fluidas, la retroalimentación es clara y los elementos expresivos permiten comprender naturalmente cuándo el asistente escucha, procesa, responde o requiere atención. |
| **75%** | La interacción visual es comprensible y fluida, aunque presenta pequeños retrasos, transiciones abruptas o inconsistencias. |
| **50%** | La interfaz permite comprender el estado general, pero existen retrasos, transiciones deficientes o elementos poco claros. |
| **25%** | La retroalimentación visual existe, pero resulta confusa o dificulta determinar el estado actual del sistema. |
| **0%** | La interfaz no proporciona información útil para comprender la interacción. |

---

## Sección 5. Ecosistema multiplataforma — 15%

**Descripción:** Evalúa la implementación del asistente como un ecosistema compuesto por un dispositivo físico, una aplicación móvil y una aplicación de escritorio capaces de compartir información y funciones.

### 5.1 Dispositivo físico — 5%

**Descripción:** Que exista un dispositivo físico funcional desde el cual pueda utilizarse directamente el asistente y recibir retroalimentación del sistema.

| Nivel | Criterio |
|:---:|---|
| **100%** | Existe un dispositivo físico completamente funcional que permite interactuar directamente con el asistente mediante voz, recibir sus respuestas y visualizar su interfaz expresiva sin depender de controles manuales externos para realizar las funciones principales. |
| **75%** | El dispositivo permite utilizar las funciones principales del asistente, pero presenta limitaciones menores, dependencia parcial de otro equipo o componentes todavía no completamente integrados. |
| **50%** | El dispositivo físico es funcional parcialmente; algunas funciones principales dependen de una computadora u operación externa. |
| **25%** | Existe un prototipo físico, pero su participación en el funcionamiento del asistente es mínima o principalmente demostrativa. |
| **0%** | No existe un dispositivo físico funcional. |

### 5.2 Aplicación móvil — 3%

**Descripción:** Que la aplicación móvil permita acceder a las funciones previstas para esta plataforma y formar parte del mismo sistema de información del asistente.

| Nivel | Criterio |
|:---:|---|
| **100%** | La aplicación móvil es funcional, permite acceder a las funciones previstas para esta plataforma y comparte correctamente la información del usuario y del asistente con el resto del ecosistema. |
| **75%** | Implementa e integra la mayoría de las funciones previstas, con algunas funciones incompletas o problemas menores de comunicación. |
| **50%** | La aplicación funciona, pero únicamente implementa parte de las funciones o presenta una integración limitada con el asistente. |
| **25%** | Existe una aplicación o prototipo navegable con funcionalidad mínima y escasa integración con el sistema. |
| **0%** | No existe una aplicación móvil funcional. |

### 5.3 Aplicación de escritorio — 3%

**Descripción:** Que exista una aplicación de escritorio funcional que permita acceder a las capacidades previstas y compartir información con el resto del ecosistema.

| Nivel | Criterio |
|:---:|---|
| **100%** | La aplicación de escritorio es funcional, permite acceder a las funciones previstas para esta plataforma y comparte correctamente información con el resto del ecosistema. |
| **75%** | Implementa e integra la mayoría de las funciones previstas, con algunas funciones incompletas o problemas menores de comunicación. |
| **50%** | El software funciona, pero únicamente implementa parte de las funciones o presenta una integración limitada. |
| **25%** | Existe un programa o prototipo ejecutable con funcionalidad mínima y escasa integración con el sistema. |
| **0%** | No existe una aplicación de escritorio funcional. |

### 5.4 Comunicación y sincronización — 4%

**Descripción:** Que el dispositivo físico, la aplicación móvil y la aplicación de escritorio intercambien la información necesaria y mantengan un estado coherente del sistema.

| Nivel | Criterio |
|:---:|---|
| **100%** | Dispositivo, aplicación móvil y escritorio comparten y sincronizan automáticamente la información requerida. Los cambios realizados desde una plataforma se reflejan correctamente en las demás cuando corresponde. |
| **75%** | Las tres plataformas se comunican y comparten la información principal, aunque existen retrasos o inconsistencias ocasionales de sincronización. |
| **50%** | Existe comunicación entre las plataformas, pero solo determinada información se comparte o alguna plataforma presenta integración incompleta. |
| **25%** | Solo dos componentes intercambian información o la comunicación requiere procedimientos manuales. |
| **0%** | Las tres implementaciones funcionan como sistemas independientes sin intercambio de información. |

---

## Sección 6. Integración y funcionamiento — 15%

**Descripción:** Evalúa la capacidad de los diferentes componentes para operar conjuntamente como un único asistente y mantener un funcionamiento estable durante su utilización.

### 6.1 Integración completa — 7%

**Descripción:** Que los módulos de voz, interpretación, funciones, respuesta, interfaz y plataformas estén integrados dentro de un flujo automático de operación.

| Nivel | Criterio |
|:---:|---|
| **100%** | El ciclo completo voz → reconocimiento → interpretación → acción → actualización del sistema → respuesta → expresión se ejecuta automáticamente y de manera consistente, integrando los módulos correspondientes sin intervención de los desarrolladores. |
| **75%** | El ciclo completo se ejecuta correctamente en la mayoría de las interacciones, aunque existen fallas ocasionales entre determinados módulos. |
| **50%** | El flujo principal funciona, pero algunos procesos no están completamente integrados o requieren intervención manual en determinadas situaciones. |
| **25%** | Solo algunos módulos están conectados; gran parte de las funcionalidades debe demostrarse de manera independiente. |
| **0%** | Los componentes únicamente funcionan de forma aislada y no existe un asistente integrado. |

### 6.2 Robustez — 4%

**Descripción:** Que el sistema pueda mantenerse operativo durante sesiones continuas y ejecutar repetidamente sus funciones sin bloqueos o fallas frecuentes.

| Nivel | Criterio |
|:---:|---|
| **100%** | El sistema mantiene su funcionamiento durante sesiones continuas de prueba, ejecuta repetidamente las funciones principales y tolera entradas válidas e inválidas sin bloqueos, cierres inesperados o pérdida de funcionalidad. |
| **75%** | El sistema funciona de manera estable durante la mayoría de las pruebas, aunque presenta fallas ocasionales de las que puede recuperarse. |
| **50%** | Las funciones principales pueden completarse, pero existen fallas frecuentes que afectan la continuidad de uso. |
| **25%** | El sistema requiere reinicios, ajustes o intervención frecuente de los desarrolladores para continuar funcionando. |
| **0%** | El sistema no puede mantener una sesión funcional de uso. |

### 6.3 Recuperación ante errores — 2%

**Descripción:** Que los errores previstos puedan detectarse y manejarse sin dejar al sistema en un estado no operativo.

| Nivel | Criterio |
|:---:|---|
| **100%** | Los errores previstos son detectados, comunicados y manejados sin interrumpir el sistema; después del error, el asistente regresa automáticamente a un estado operativo válido. |
| **75%** | El sistema se recupera automáticamente de la mayoría de los errores previstos, aunque algunos requieren repetir la interacción. |
| **50%** | Solo determinados errores cuentan con mecanismos de recuperación y otros requieren acciones del usuario. |
| **25%** | La mayoría de los errores requieren intervención manual de los desarrolladores o reiniciar algún componente. |
| **0%** | Los errores dejan al sistema en un estado no operativo o provocan su cierre. |

### 6.4 Rendimiento y tiempos de respuesta — 2%

**Descripción:** Que los tiempos necesarios para reconocer, interpretar, ejecutar y responder permitan mantener una interacción práctica con el asistente.

| Nivel | Criterio |
|:---:|---|
| **100%** | Los tiempos de captura, reconocimiento, interpretación, ejecución y respuesta permiten mantener una interacción continua y natural, sin esperas que dificulten el uso. |
| **75%** | Existen retrasos ocasionales, pero no interfieren significativamente con el uso normal del asistente. |
| **50%** | Los retrasos son frecuentes y perceptibles, aunque todavía permiten completar las interacciones. |
| **25%** | Los tiempos de respuesta dificultan considerablemente la interacción y obligan al usuario a esperar constantemente. |
| **0%** | Los tiempos de respuesta hacen impráctico utilizar el sistema. |

---

## Sección 7. Ingeniería y calidad del desarrollo — 5%

**Descripción:** Evalúa la aplicación de prácticas de ingeniería de software que permitan comprender, mantener, instalar y continuar el desarrollo del sistema.

### 7.1 Calidad y organización del código — 2%

**Descripción:** Que el código desarrollado mantenga una estructura modular y comprensible, coherente con la arquitectura propuesta.

| Nivel | Criterio |
|:---:|---|
| **100%** | El código está organizado en módulos con responsabilidades claramente definidas, utiliza convenciones consistentes, evita duplicación innecesaria y corresponde con la arquitectura documentada. |
| **75%** | El código presenta una estructura clara y modular, aunque existen problemas menores de organización, acoplamiento o consistencia. |
| **50%** | El código es comprensible y funcional, pero existen módulos excesivamente acoplados, duplicación o responsabilidades mezcladas. |
| **25%** | El código presenta organización deficiente, alta dependencia entre componentes y resulta difícil identificar responsabilidades. |
| **0%** | No se entrega código evaluable, este no corresponde al sistema presentado o su organización impide razonablemente su revisión. |

### 7.2 Control de versiones y trabajo colaborativo — 1%

**Descripción:** Que el repositorio permita comprobar el proceso de desarrollo y la participación de los integrantes del equipo.

| Nivel | Criterio |
|:---:|---|
| **100%** | El repositorio muestra desarrollo continuo durante el proyecto, contribuciones identificables de los integrantes, commits descriptivos y uso organizado de ramas, integración o mecanismos equivalentes de colaboración. |
| **75%** | Existe desarrollo continuo y participación identificable de la mayoría del equipo, aunque el uso de ramas, commits o integración presenta inconsistencias. |
| **50%** | El repositorio contiene el historial del proyecto, pero existen cargas grandes, periodos sin actividad o dificultad para identificar claramente las contribuciones. |
| **25%** | El repositorio se utiliza principalmente como almacenamiento o respaldo y no refleja adecuadamente el proceso de desarrollo colaborativo. |
| **0%** | No existe repositorio o historial de desarrollo verificable. |

### 7.3 Documentación técnica — 1%

**Descripción:** Que la documentación permita comprender la arquitectura, configuración, instalación y operación del asistente sin depender exclusivamente de explicaciones de sus desarrolladores.

| Nivel | Criterio |
|:---:|---|
| **100%** | La documentación permite comprender la arquitectura, componentes, dependencias, configuración, comunicación, instalación y operación del sistema, e incluye la información necesaria para continuar su desarrollo. |
| **75%** | Documenta correctamente los elementos principales, pero existen omisiones menores que no impiden comprender o utilizar el proyecto. |
| **50%** | Existe documentación de instalación y funcionamiento, pero la arquitectura, configuración o componentes están descritos parcialmente. |
| **25%** | La documentación es mínima, desactualizada o insuficiente para comprender el sistema sin explicación de los desarrolladores. |
| **0%** | No existe documentación técnica. |

### 7.4 Instalación y reproducibilidad — 1%

**Descripción:** Que el proyecto pueda instalarse, configurarse y ejecutarse nuevamente utilizando únicamente los archivos y las instrucciones proporcionadas por el equipo.

| Nivel | Criterio |
|:---:|---|
| **100%** | El sistema puede instalarse, configurarse y ejecutarse en un entorno compatible siguiendo exclusivamente las instrucciones y recursos entregados por el equipo. |
| **75%** | Puede reproducirse siguiendo la documentación, aunque requiere pequeños ajustes o correcciones no documentadas. |
| **50%** | Es posible instalarlo, pero requiere asistencia del equipo para resolver dependencias, configuración o pasos faltantes. |
| **25%** | El sistema únicamente puede ejecutarse correctamente en los equipos utilizados durante el desarrollo o requiere una configuración no documentada considerable. |
| **0%** | No es posible instalar o ejecutar el proyecto a partir de los recursos entregados. |

---

## Resumen de ponderación

| Sección | Ponderación |
|---|:---:|
| **Sección 1. Diseño y arquitectura** | **15%** |
| 1.1 Arquitectura del sistema | 6% |
| 1.2 Diseño de interacción | 5% |
| 1.3 Diseño de interfaces | 4% |
| **Sección 2. Interacción por voz** | **20%** |
| 2.1 Reconocimiento de voz | 7% |
| 2.2 Interpretación de comandos | 8% |
| 2.3 Manejo de entradas no reconocidas | 5% |
| **Sección 3. Funciones del asistente** | **20%** |
| 3.1 Consultas básicas | 4% |
| 3.2 Sistema de recordatorios | 8% |
| 3.3 Respuesta a preguntas básicas | 5% |
| 3.4 Contexto de interacción | 3% |
| **Sección 4. Interfaz expresiva** | **10%** |
| 4.1 Expresión visual | 5% |
| 4.2 Correspondencia expresión-estado | 3% |
| 4.3 Calidad de interacción | 2% |
| **Sección 5. Ecosistema multiplataforma** | **15%** |
| 5.1 Dispositivo físico | 5% |
| 5.2 Aplicación móvil | 3% |
| 5.3 Aplicación de escritorio | 3% |
| 5.4 Comunicación y sincronización | 4% |
| **Sección 6. Integración y funcionamiento** | **15%** |
| 6.1 Integración completa | 7% |
| 6.2 Robustez | 4% |
| 6.3 Recuperación ante errores | 2% |
| 6.4 Rendimiento y tiempos de respuesta | 2% |
| **Sección 7. Ingeniería y calidad del desarrollo** | **5%** |
| 7.1 Calidad y organización del código | 2% |
| 7.2 Control de versiones y trabajo colaborativo | 1% |
| 7.3 Documentación técnica | 1% |
| 7.4 Instalación y reproducibilidad | 1% |
| **TOTAL** | **100%** |
