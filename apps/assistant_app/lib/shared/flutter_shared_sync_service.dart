// P9 - FlutterSharedSyncService: comunicacion con el backend, compartida por movil y escritorio.
//
// - REST para CRUD, historial, ajustes y emparejamiento.
// - WebSocket para eventos en vivo (estado del dispositivo, cambios, disparos).
// - Copia local en SQLite: la app muestra datos aunque no haya red, y las
//   operaciones hechas sin conexion se guardan en `pending_ops` y se envian
//   al reconectar (mismo principio "offline primero" que el dispositivo).

import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;
import 'package:path/path.dart' as p;
import 'package:shared_preferences/shared_preferences.dart';
import 'package:sqflite/sqflite.dart';
import 'package:web_socket_channel/web_socket_channel.dart';

import 'models.dart';

class ApiException implements Exception {
  final int status;
  final String message;
  ApiException(this.status, this.message);
  @override
  String toString() => 'ApiException($status): $message';
}

class FlutterSharedSyncService {
  FlutterSharedSyncService({required this.origin});

  /// "mobile" o "desktop": se guarda en cada recordatorio creado desde aqui.
  final String origin;

  String baseUrl = 'http://localhost:8000';
  String? _token;
  Database? _db;
  WebSocketChannel? _channel;
  Timer? _reconnect;
  bool _disposed = false;

  final ValueNotifier<List<Reminder>> reminders = ValueNotifier(const []);
  final ValueNotifier<String> deviceState = ValueNotifier('ESPERA');
  final ValueNotifier<bool> online = ValueNotifier(false);
  final ValueNotifier<String?> lastAssistantText = ValueNotifier(null);
  final StreamController<LiveEvent> _events = StreamController.broadcast();

  bool get isLoggedIn => _token != null;

  // ------------------------------------------------------------ sesion
  Future<void> init() async {
    final prefs = await SharedPreferences.getInstance();
    baseUrl = prefs.getString('base_url') ?? baseUrl;
    _token = prefs.getString('token');
    _db = await openDatabase(
      p.join(await getDatabasesPath(), 'assistant_app.db'),
      version: 1,
      onCreate: (db, _) async {
        await db.execute('CREATE TABLE reminders (id TEXT PRIMARY KEY, json TEXT NOT NULL, due_at TEXT NOT NULL)');
        await db.execute('CREATE TABLE pending_ops (id INTEGER PRIMARY KEY AUTOINCREMENT, method TEXT, path TEXT, body TEXT)');
        await db.execute('CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)');
      },
    );
    await _loadLocal();
  }

  Future<void> login(String url, String email, String password, {bool register = false}) async {
    baseUrl = url.trim().replaceAll(RegExp(r'/+$'), '');
    final res = await http.post(Uri.parse('$baseUrl/auth/${register ? 'register' : 'login'}'),
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({'email': email.trim(), 'password': password}));
    if (res.statusCode >= 300) throw ApiException(res.statusCode, _detail(res));
    _token = (jsonDecode(res.body) as Map<String, dynamic>)['access_token'] as String;
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString('base_url', baseUrl);
    await prefs.setString('token', _token!);
  }

  Future<void> logout() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove('token');
    _token = null;
    await _channel?.sink.close();
    await _db?.delete('reminders');
    await _db?.delete('meta');
    reminders.value = const [];
  }

  // -------------------------------------------- API del diagrama de clases
  /// Baja los cambios desde el ultimo cursor y sube operaciones pendientes.
  Future<void> syncLocalSQLiteWithBackend() async {
    if (_token == null) return;
    await _flushPending();
    final cursor = int.tryParse(await _meta('cursor') ?? '0') ?? 0;
    final data = await _request('GET', '/sync?since=$cursor') as Map<String, dynamic>;
    final batch = _db!.batch();
    for (final raw in (data['reminders'] as List)) {
      final r = Reminder.fromJson(raw as Map<String, dynamic>);
      if (r.deletedAt != null) {
        batch.delete('reminders', where: 'id = ?', whereArgs: [r.id]);
      } else {
        batch.insert('reminders', {'id': r.id, 'json': jsonEncode(raw), 'due_at': r.dueAt.toIso8601String()},
            conflictAlgorithm: ConflictAlgorithm.replace);
      }
    }
    await batch.commit(noResult: true);
    await _setMeta('cursor', '${data['cursor']}');
    await _loadLocal();
  }

  /// Flujo de eventos en vivo. Se reconecta solo si se cae la conexion.
  Stream<LiveEvent> listenWebSocketStream() {
    _connect();
    return _events.stream;
  }

  // ---------------------------------------------------------------- CRUD
  Future<void> createReminder(String content, DateTime dueAt, {String? recurrence}) async {
    final body = {'content': content, 'due_at': dueAt.toUtc().toIso8601String(), 'recurrence': recurrence, 'origin': origin};
    await _mutate('POST', '/reminders', body);
  }

  Future<void> updateReminder(Reminder r, {String? content, DateTime? dueAt, String? status}) async {
    final body = <String, dynamic>{'origin': origin};
    if (content != null) body['content'] = content;
    if (dueAt != null) body['due_at'] = dueAt.toUtc().toIso8601String();
    if (status != null) body['status'] = status;
    await _mutate('PUT', '/reminders/${r.id}', body);
  }

  Future<void> deleteReminder(Reminder r) async {
    await _db!.delete('reminders', where: 'id = ?', whereArgs: [r.id]); // respuesta inmediata en la UI
    await _loadLocal();
    await _mutate('DELETE', '/reminders/${r.id}', null);
  }

  // ------------------------------------------------- historial y extras
  Future<List<Turn>> history({String? query}) async {
    final q = (query == null || query.isEmpty) ? '' : '?q=${Uri.encodeQueryComponent(query)}';
    final data = await _request('GET', '/history$q') as List;
    return data.map((e) => Turn.fromJson(e as Map<String, dynamic>)).toList();
  }

  Future<String> historyCsv({String? query}) async {
    final q = (query == null || query.isEmpty) ? '' : '?q=${Uri.encodeQueryComponent(query)}';
    final res = await http.get(Uri.parse('$baseUrl/history/export.csv$q'), headers: _headers());
    if (res.statusCode >= 300) throw ApiException(res.statusCode, _detail(res));
    return utf8.decode(res.bodyBytes);
  }

  Future<List<DeviceInfo>> devices() async {
    final data = await _request('GET', '/devices') as List;
    return data.map((e) => DeviceInfo.fromJson(e as Map<String, dynamic>)).toList();
  }

  Future<Map<String, dynamic>> settings() async => await _request('GET', '/settings') as Map<String, dynamic>;

  Future<void> saveSettings(Map<String, dynamic> s) async => _request('PUT', '/settings', s);

  /// token: contenido del QR que muestra el dispositivo.
  Future<void> pairDevice(String qrContent) async {
    var token = qrContent.trim();
    try {
      final parsed = jsonDecode(qrContent);
      if (parsed is Map && parsed['token'] is String) token = parsed['token'] as String;
    } catch (_) {/* el QR puede traer el codigo directo */}
    await _request('POST', '/devices/pair', {'token': token});
  }

  Future<void> registerPushToken(String token, String platform) =>
      _request('POST', '/push/register', {'token': token, 'platform': platform});

  /// Manda una instruccion escrita al dispositivo (chat de texto, criterio 5.2/5.3).
  void sendTextToDevice(String text) {
    _channel?.sink.add(jsonEncode({'topic': 'text.input', 'payload': {'text': text, 'source': origin}}));
  }

  void dispose() {
    _disposed = true;
    _reconnect?.cancel();
    _channel?.sink.close();
    _events.close();
  }

  // ------------------------------------------------------------- internos
  Future<void> _mutate(String method, String path, Map<String, dynamic>? body) async {
    try {
      await _request(method, path, body);
      await syncLocalSQLiteWithBackend();
    } on ApiException {
      rethrow; // error del servidor (validacion): se muestra al usuario
    } catch (_) {
      // Sin red: se guarda para despues
      await _db!.insert('pending_ops', {'method': method, 'path': path, 'body': body == null ? null : jsonEncode(body)});
      online.value = false;
    }
  }

  Future<void> _flushPending() async {
    final ops = await _db!.query('pending_ops', orderBy: 'id');
    for (final op in ops) {
      final body = op['body'] == null ? null : jsonDecode(op['body'] as String) as Map<String, dynamic>;
      try {
        await _request(op['method'] as String, op['path'] as String, body);
      } on ApiException catch (e) {
        if (e.status >= 500) return; // reintentar despues
      }
      await _db!.delete('pending_ops', where: 'id = ?', whereArgs: [op['id']]);
    }
  }

  Future<dynamic> _request(String method, String path, [Map<String, dynamic>? body]) async {
    final uri = Uri.parse('$baseUrl$path');
    final req = http.Request(method, uri)..headers.addAll(_headers());
    if (body != null) req.body = jsonEncode(body);
    final streamed = await req.send().timeout(const Duration(seconds: 8));
    final res = await http.Response.fromStream(streamed);
    if (res.statusCode == 401) {
      throw ApiException(401, 'Sesión expirada, inicia sesión de nuevo');
    }
    if (res.statusCode >= 300) throw ApiException(res.statusCode, _detail(res));
    online.value = true;
    if (res.body.isEmpty) return null;
    return jsonDecode(utf8.decode(res.bodyBytes));
  }

  Map<String, String> _headers() =>
      {'Content-Type': 'application/json', if (_token != null) 'Authorization': 'Bearer $_token'};

  String _detail(http.Response res) {
    try {
      return ((jsonDecode(res.body) as Map<String, dynamic>)['detail'] ?? res.body).toString();
    } catch (_) {
      return res.body;
    }
  }

  void _connect() {
    if (_token == null || _disposed) return;
    _reconnect?.cancel();
    final wsUrl = '${baseUrl.replaceFirst('https://', 'wss://').replaceFirst('http://', 'ws://')}/ws?token=$_token';
    try {
      _channel = WebSocketChannel.connect(Uri.parse(wsUrl));
    } catch (_) {
      _scheduleReconnect();
      return;
    }
    online.value = true;
    syncLocalSQLiteWithBackend().catchError((_) {});
    _channel!.stream.listen(
      (raw) => _onMessage(raw as String),
      onDone: _scheduleReconnect,
      onError: (_) => _scheduleReconnect(),
      cancelOnError: true,
    );
  }

  void _scheduleReconnect() {
    online.value = false;
    if (_disposed) return;
    _reconnect = Timer(const Duration(seconds: 5), _connect);
  }

  void _onMessage(String raw) {
    final msg = jsonDecode(raw) as Map<String, dynamic>;
    final event = LiveEvent(msg['topic'] as String, (msg['payload'] as Map?)?.cast<String, dynamic>() ?? {});
    switch (event.topic) {
      case 'device.state':
        deviceState.value = (event.payload['state'] as String?) ?? 'ESPERA';
        break;
      case 'reminder.created':
      case 'reminder.updated':
      case 'reminder.deleted':
        syncLocalSQLiteWithBackend().catchError((_) {});
        break;
      case 'turn.created':
        lastAssistantText.value = event.payload['response_text'] as String?;
        break;
    }
    if (!_events.isClosed) _events.add(event);
  }

  Future<void> _loadLocal() async {
    final rows = await _db!.query('reminders', orderBy: 'due_at');
    reminders.value =
        rows.map((r) => Reminder.fromJson(jsonDecode(r['json'] as String) as Map<String, dynamic>)).toList();
  }

  Future<String?> _meta(String key) async {
    final rows = await _db!.query('meta', where: 'key = ?', whereArgs: [key]);
    return rows.isEmpty ? null : rows.first['value'] as String;
  }

  Future<void> _setMeta(String key, String value) =>
      _db!.insert('meta', {'key': key, 'value': value}, conflictAlgorithm: ConflictAlgorithm.replace);
}
