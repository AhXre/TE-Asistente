// P9 - MobileAppModule (Android/iOS): estado en vivo, CRUD de bolsillo,
// emparejamiento por QR y notificaciones push (criterio 5.2).

import 'dart:async';
import 'dart:io';

import 'package:firebase_core/firebase_core.dart';
import 'package:firebase_messaging/firebase_messaging.dart';
import 'package:flutter/material.dart';
import 'package:mobile_scanner/mobile_scanner.dart';

import '../shared/common_widgets.dart';
import '../shared/design_tokens.dart';
import '../shared/flutter_shared_sync_service.dart';
import '../shared/models.dart';

class MobileAppModule extends StatefulWidget {
  const MobileAppModule({super.key, required this.sync, required this.tokens, required this.onLogout});

  final FlutterSharedSyncService sync;
  final DesignTokens tokens;
  final VoidCallback onLogout;

  @override
  State<MobileAppModule> createState() => _MobileAppModuleState();
}

class _MobileAppModuleState extends State<MobileAppModule> {
  int _tab = 0;
  StreamSubscription<LiveEvent>? _events;

  @override
  void initState() {
    super.initState();
    _events = widget.sync.listenWebSocketStream().listen((event) {
      if (event.topic == 'reminder.fired' && mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(
          content: Text('Recordatorio: ${event.payload['content'] ?? ''}'),
          duration: const Duration(seconds: 8),
        ));
      }
    });
    handleFCMPushNotification();
  }

  @override
  void dispose() {
    _events?.cancel();
    super.dispose();
  }

  // -------------------------------------------- API del diagrama de clases
  Future<void> scanQRToPairDevice() async {
    final code = await Navigator.of(context).push<String>(MaterialPageRoute(builder: (_) => const _QrScannerPage()));
    if (code == null || !mounted) return;
    try {
      await widget.sync.pairDevice(code);
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(const SnackBar(content: Text('Dispositivo emparejado. Ya comparten recordatorios.')));
      }
    } catch (e) {
      if (mounted) showError(context, e);
    }
  }

  /// Push con FCM. Requiere configurar Firebase (ver apps/assistant_app/README.md).
  /// Si Firebase no esta configurado, la app sigue funcionando con avisos por WebSocket.
  Future<void> handleFCMPushNotification() async {
    if (!(Platform.isAndroid || Platform.isIOS)) return;
    try {
      await Firebase.initializeApp();
      final fcm = FirebaseMessaging.instance;
      await fcm.requestPermission();
      final token = await fcm.getToken();
      if (token != null) await widget.sync.registerPushToken(token, Platform.isIOS ? 'ios' : 'android');
      FirebaseMessaging.onMessage.listen((msg) {
        final body = msg.notification?.body ?? msg.data['content']?.toString() ?? '';
        if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Recordatorio: $body')));
      });
      fcm.onTokenRefresh.listen((t) => widget.sync.registerPushToken(t, Platform.isIOS ? 'ios' : 'android'));
    } catch (e) {
      debugPrint('FCM no disponible: $e');
    }
  }

  Widget showRemindersCRUD() => ValueListenableBuilder<List<Reminder>>(
        valueListenable: widget.sync.reminders,
        builder: (_, items, __) => RefreshIndicator(
          onRefresh: widget.sync.syncLocalSQLiteWithBackend,
          child: ReminderList(
            sync: widget.sync,
            items: items.where((r) => !r.isDone).toList(),
            emptyText: 'No tienes recordatorios pendientes.\nDíselo al asistente o toca +.',
          ),
        ),
      );

  // ---------------------------------------------------------------- UI
  @override
  Widget build(BuildContext context) {
    final pages = [
      LiveAssistantPanel(sync: widget.sync, tokens: widget.tokens),
      showRemindersCRUD(),
      HistoryView(sync: widget.sync),
      _SettingsPage(sync: widget.sync, onPair: scanQRToPairDevice, onLogout: widget.onLogout),
    ];
    return Scaffold(
      appBar: AppBar(title: const Text('Asistente')),
      body: SafeArea(child: pages[_tab]),
      floatingActionButton: _tab == 1
          ? FloatingActionButton(onPressed: () => showReminderEditor(context, widget.sync), child: const Icon(Icons.add))
          : null,
      bottomNavigationBar: NavigationBar(
        selectedIndex: _tab,
        onDestinationSelected: (i) => setState(() => _tab = i),
        destinations: const [
          NavigationDestination(icon: Icon(Icons.face), label: 'Asistente'),
          NavigationDestination(icon: Icon(Icons.notifications), label: 'Recordatorios'),
          NavigationDestination(icon: Icon(Icons.history), label: 'Historial'),
          NavigationDestination(icon: Icon(Icons.settings), label: 'Ajustes'),
        ],
      ),
    );
  }
}

class _QrScannerPage extends StatefulWidget {
  const _QrScannerPage();

  @override
  State<_QrScannerPage> createState() => _QrScannerPageState();
}

class _QrScannerPageState extends State<_QrScannerPage> {
  bool _done = false;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Escanea el código del asistente')),
      body: MobileScanner(
        onDetect: (capture) {
          final value = capture.barcodes.isEmpty ? null : capture.barcodes.first.rawValue;
          if (value != null && !_done) {
            _done = true;
            Navigator.of(context).pop(value);
          }
        },
      ),
    );
  }
}

class _SettingsPage extends StatefulWidget {
  const _SettingsPage({required this.sync, required this.onPair, required this.onLogout});
  final FlutterSharedSyncService sync;
  final Future<void> Function() onPair;
  final VoidCallback onLogout;

  @override
  State<_SettingsPage> createState() => _SettingsPageState();
}

class _SettingsPageState extends State<_SettingsPage> {
  final _name = TextEditingController();
  final _quiet = TextEditingController();
  Map<String, dynamic>? _settings;

  @override
  void initState() {
    super.initState();
    widget.sync.settings().then((s) {
      if (!mounted) return;
      setState(() {
        _settings = s;
        _name.text = s['assistant_name'] as String? ?? 'Nova';
        _quiet.text = s['quiet_hours'] as String? ?? '22:00-07:00';
      });
    }).catchError((Object _) {});
  }

  @override
  Widget build(BuildContext context) {
    return ListView(padding: const EdgeInsets.all(16), children: [
      ListTile(
        leading: const Icon(Icons.qr_code_scanner),
        title: const Text('Emparejar dispositivo'),
        subtitle: const Text('Escanea el QR que muestra el asistente'),
        onTap: widget.onPair,
      ),
      const Divider(),
      TextField(controller: _name, decoration: const InputDecoration(labelText: 'Nombre del asistente')),
      TextField(controller: _quiet, decoration: const InputDecoration(labelText: 'Horario silencioso (HH:MM-HH:MM)')),
      const SizedBox(height: 12),
      FilledButton(
        onPressed: _settings == null
            ? null
            : () async {
                try {
                  await widget.sync.saveSettings({..._settings!, 'assistant_name': _name.text, 'quiet_hours': _quiet.text});
                  if (context.mounted) {
                    ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Ajustes guardados')));
                  }
                } catch (e) {
                  if (context.mounted) showError(context, e);
                }
              },
        child: const Text('Guardar ajustes'),
      ),
      const Divider(height: 32),
      OutlinedButton.icon(onPressed: widget.onLogout, icon: const Icon(Icons.logout), label: const Text('Cerrar sesión')),
    ]);
  }
}
