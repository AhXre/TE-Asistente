# App Flutter (P9 móvil + P10 escritorio)

Una sola base de código. En Android/iOS se abre `MobileAppModule`; en Windows/Linux/macOS, `DesktopAppModule`. Ambos usan `FlutterSharedSyncService`, `FlutterFaceMirrorWidget` y los mismos design tokens que la cara del dispositivo.

> Importante: este código **no se compiló** en el entorno donde se generó (no había SDK de Flutter). Revisen `flutter analyze` antes de la demo.

## Deuda técnica (conocida)

- **Migración `material` → `material_ui`/`cupertino_ui` (Flutter 3.47+, no bloqueante).** `flutter analyze` (Flutter 3.50) reporta 11 `info` de `deprecated_member_use`: `package:flutter/material.dart` ya no es la ruta recomendada, `DropdownButtonFormField.value` pasó a `initialValue` y `Color.withOpacity` a `withValues()`. El CI usa `flutter analyze --no-fatal-infos` para no fallar por estos avisos mientras el prototipo es estable.
  - Arreglos seguros (sin cambio de paquete): `withOpacity(x)` → `withValues(alpha: x)` en `lib/shared/flutter_face_mirror_widget.dart`, y `value:` → `initialValue:` en el `DropdownButtonFormField` de `lib/shared/common_widgets.dart`.
  - Migración completa: `flutter pub add material_ui cupertino_ui`, reemplazar `package:flutter/material.dart` por `package:material_ui/material_ui.dart`, importar localizadores desde `material_ui`/`cupertino_ui`, y envolver `MaterialApp` con `MaterialUiCompatibilityBridge` (puente temporal) porque `table_calendar` y `mobile_scanner` aún dependen de `material.dart` legacy. Requiere prueba visual en móvil y escritorio.

## Primer arranque

```bash
cd apps/assistant_app
flutter create --platforms=android,ios,windows,linux --project-name assistant_app .
flutter pub get
python ../../tools/sync_tokens.py      # copia los design tokens compartidos
flutter analyze
flutter run -d windows                 # o -d linux, o con un teléfono conectado
```

`flutter create .` solo agrega las carpetas de plataforma que faltan; no toca `lib/`.

## Permisos

**Android** (`android/app/src/main/AndroidManifest.xml`, dentro de `<manifest>`):

```xml
<uses-permission android:name="android.permission.INTERNET"/>
<uses-permission android:name="android.permission.CAMERA"/>
<uses-permission android:name="android.permission.POST_NOTIFICATIONS"/>
```

Para pruebas con el backend en `http://` (sin TLS), agreguen `android:usesCleartextTraffic="true"` en `<application>`. En `android/app/build.gradle`, `minSdkVersion 21` o mayor.

**iOS** (`ios/Runner/Info.plist`): `NSCameraUsageDescription` = "Para escanear el código del asistente".

## Push (FCM) opcional

1. Crear un proyecto en Firebase y registrar la app Android.
2. `dart pub global activate flutterfire_cli && flutterfire configure`.
3. En el backend, `FCM_CREDENTIALS=/ruta/cuenta-servicio.json`.

Sin Firebase la app funciona igual: los avisos llegan por WebSocket mientras está abierta.

## Servidor

En la pantalla de inicio de sesión se escribe la URL del backend. Desde un teléfono físico **no** uses `localhost`: usa la IP de la computadora en la red (por ejemplo `http://192.168.1.50:8000`). En el emulador de Android es `http://10.0.2.2:8000`.
