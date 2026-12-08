// Asistente Tecnologico Inteligente - app Flutter unica para movil (P9) y escritorio (P10).
// La plataforma decide que modulo se muestra; ambos comparten servicio, tokens y cara.

import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:intl/date_symbol_data_local.dart';
import 'package:sqflite_common_ffi/sqflite_ffi.dart';

import 'desktop/desktop_app_module.dart';
import 'mobile/mobile_app_module.dart';
import 'shared/common_widgets.dart';
import 'shared/design_tokens.dart';
import 'shared/flutter_shared_sync_service.dart';

bool get isMobile => Platform.isAndroid || Platform.isIOS;

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  if (!isMobile) {
    sqfliteFfiInit(); // SQLite en Windows/Linux/macOS
    databaseFactory = databaseFactoryFfi;
  }
  await initializeDateFormatting('es');
  final tokens = await DesignTokens.load();
  final sync = FlutterSharedSyncService(origin: isMobile ? 'mobile' : 'desktop');
  await sync.init();
  runApp(AssistantApp(tokens: tokens, sync: sync));
}

class AssistantApp extends StatefulWidget {
  const AssistantApp({super.key, required this.tokens, required this.sync});
  final DesignTokens tokens;
  final FlutterSharedSyncService sync;

  @override
  State<AssistantApp> createState() => _AssistantAppState();
}

class _AssistantAppState extends State<AssistantApp> {
  late bool _loggedIn = widget.sync.isLoggedIn;

  Future<void> _logout() async {
    await widget.sync.logout();
    setState(() => _loggedIn = false);
  }

  @override
  Widget build(BuildContext context) {
    final home = !_loggedIn
        ? LoginScreen(sync: widget.sync, onLoggedIn: () => setState(() => _loggedIn = true))
        : isMobile
            ? MobileAppModule(sync: widget.sync, tokens: widget.tokens, onLogout: _logout)
            : DesktopAppModule(sync: widget.sync, tokens: widget.tokens, onLogout: _logout);
    return MaterialApp(
      title: 'Asistente',
      debugShowCheckedModeBanner: false,
      theme: widget.tokens.theme(Brightness.light),
      darkTheme: widget.tokens.theme(Brightness.dark),
      locale: const Locale('es', 'MX'),
      supportedLocales: const [Locale('es', 'MX'), Locale('es'), Locale('en')],
      localizationsDelegates: const [
        GlobalMaterialLocalizations.delegate,
        GlobalWidgetsLocalizations.delegate,
        GlobalCupertinoLocalizations.delegate,
      ],
      home: home,
    );
  }
}
