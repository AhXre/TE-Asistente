// P9 - Pantallas y widgets reutilizados por movil y escritorio.

import 'package:flutter/material.dart';
import 'package:intl/intl.dart';

import 'design_tokens.dart';
import 'flutter_face_mirror_widget.dart';
import 'flutter_shared_sync_service.dart';
import 'models.dart';

final DateFormat kDateTimeFmt = DateFormat("EEE d 'de' MMM, HH:mm", 'es');
final DateFormat kTimeFmt = DateFormat('HH:mm', 'es');

void showError(BuildContext context, Object error) {
  final msg = error is ApiException ? error.message : 'Sin conexión. El cambio se enviará al reconectar.';
  ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(msg)));
}

// ---------------------------------------------------------------- Login
class LoginScreen extends StatefulWidget {
  const LoginScreen({super.key, required this.sync, required this.onLoggedIn});
  final FlutterSharedSyncService sync;
  final VoidCallback onLoggedIn;

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  late final TextEditingController _url = TextEditingController(text: widget.sync.baseUrl);
  final _email = TextEditingController();
  final _pass = TextEditingController();
  bool _busy = false;

  Future<void> _go(bool register) async {
    setState(() => _busy = true);
    try {
      await widget.sync.login(_url.text, _email.text, _pass.text, register: register);
      widget.onLoggedIn();
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
            SnackBar(content: Text(e is ApiException ? e.message : 'No se pudo conectar con $e')));
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 380),
          child: ListView(
            shrinkWrap: true,
            padding: const EdgeInsets.all(24),
            children: [
              Text('Asistente', style: Theme.of(context).textTheme.headlineMedium, textAlign: TextAlign.center),
              const SizedBox(height: 24),
              TextField(controller: _url, decoration: const InputDecoration(labelText: 'Servidor')),
              TextField(
                  controller: _email,
                  keyboardType: TextInputType.emailAddress,
                  decoration: const InputDecoration(labelText: 'Correo')),
              TextField(controller: _pass, obscureText: true, decoration: const InputDecoration(labelText: 'Contraseña')),
              const SizedBox(height: 24),
              FilledButton(onPressed: _busy ? null : () => _go(false), child: const Text('Iniciar sesión')),
              TextButton(onPressed: _busy ? null : () => _go(true), child: const Text('Crear cuenta')),
            ],
          ),
        ),
      ),
    );
  }
}

// ------------------------------------------------------ Panel en vivo
/// Cara + estado del dispositivo + chat de texto hacia el dispositivo.
class LiveAssistantPanel extends StatefulWidget {
  const LiveAssistantPanel({super.key, required this.sync, required this.tokens});
  final FlutterSharedSyncService sync;
  final DesignTokens tokens;

  @override
  State<LiveAssistantPanel> createState() => _LiveAssistantPanelState();
}

class _LiveAssistantPanelState extends State<LiveAssistantPanel> {
  final _ctrl = TextEditingController();

  void _send() {
    final text = _ctrl.text.trim();
    if (text.isEmpty) return;
    widget.sync.sendTextToDevice(text);
    _ctrl.clear();
  }

  @override
  Widget build(BuildContext context) {
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        FlutterFaceMirrorWidget.renderLiveState(widget.tokens, widget.sync.deviceState),
        const SizedBox(height: 12),
        ValueListenableBuilder<String?>(
          valueListenable: widget.sync.lastAssistantText,
          builder: (_, text, __) => text == null
              ? const SizedBox.shrink()
              : Card(child: ListTile(leading: const Icon(Icons.record_voice_over), title: Text(text))),
        ),
        const SizedBox(height: 12),
        Row(children: [
          Expanded(
            child: TextField(
              controller: _ctrl,
              onSubmitted: (_) => _send(),
              decoration: const InputDecoration(
                hintText: 'Escríbele al asistente: "recuérdame…"',
                border: OutlineInputBorder(),
              ),
            ),
          ),
          const SizedBox(width: 8),
          IconButton.filled(onPressed: _send, icon: const Icon(Icons.send)),
        ]),
        ValueListenableBuilder<bool>(
          valueListenable: widget.sync.online,
          builder: (_, on, __) => Padding(
            padding: const EdgeInsets.only(top: 8),
            child: Text(on ? 'Conectado' : 'Sin conexión: los cambios se guardan y se envían después',
                style: Theme.of(context).textTheme.bodySmall),
          ),
        ),
      ],
    );
  }
}

// --------------------------------------------------- Editor de recordatorio
Future<void> showReminderEditor(BuildContext context, FlutterSharedSyncService sync,
    {Reminder? existing, DateTime? initialDay}) async {
  final content = TextEditingController(text: existing?.content ?? '');
  var due = existing?.dueAt ??
      (initialDay ?? DateTime.now()).copyWith(hour: DateTime.now().hour + 1, minute: 0, second: 0);
  String? recurrence = existing?.recurrence;

  await showDialog<void>(
    context: context,
    builder: (ctx) => StatefulBuilder(
      builder: (ctx, setLocal) => AlertDialog(
        title: Text(existing == null ? 'Nuevo recordatorio' : 'Editar recordatorio'),
        content: Column(mainAxisSize: MainAxisSize.min, children: [
          TextField(controller: content, autofocus: true, decoration: const InputDecoration(labelText: '¿Qué te recuerdo?')),
          const SizedBox(height: 12),
          ListTile(
            contentPadding: EdgeInsets.zero,
            leading: const Icon(Icons.event),
            title: Text(kDateTimeFmt.format(due)),
            onTap: () async {
              final d = await showDatePicker(
                  context: ctx, initialDate: due, firstDate: DateTime.now().subtract(const Duration(days: 1)),
                  lastDate: DateTime.now().add(const Duration(days: 365 * 3)));
              if (d == null || !ctx.mounted) return;
              final t = await showTimePicker(context: ctx, initialTime: TimeOfDay.fromDateTime(due));
              if (t == null) return;
              setLocal(() => due = DateTime(d.year, d.month, d.day, t.hour, t.minute));
            },
          ),
          DropdownButtonFormField<String?>(
            value: recurrence,
            decoration: const InputDecoration(labelText: 'Repetir'),
            items: const [
              DropdownMenuItem(value: null, child: Text('No repetir')),
              DropdownMenuItem(value: 'diaria', child: Text('Todos los días')),
              DropdownMenuItem(value: 'semanal', child: Text('Cada semana')),
              DropdownMenuItem(value: 'mensual', child: Text('Cada mes')),
            ],
            onChanged: (v) => setLocal(() => recurrence = v),
          ),
        ]),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Cancelar')),
          FilledButton(
            onPressed: () async {
              if (content.text.trim().isEmpty) return;
              Navigator.pop(ctx);
              try {
                if (existing == null) {
                  await sync.createReminder(content.text.trim(), due, recurrence: recurrence);
                } else {
                  await sync.updateReminder(existing, content: content.text.trim(), dueAt: due);
                }
              } catch (e) {
                if (context.mounted) showError(context, e);
              }
            },
            child: const Text('Guardar'),
          ),
        ],
      ),
    ),
  );
}

/// Lista de recordatorios con editar, completar y borrar (con confirmacion).
class ReminderList extends StatelessWidget {
  const ReminderList({super.key, required this.sync, required this.items, this.emptyText = 'Sin recordatorios'});
  final FlutterSharedSyncService sync;
  final List<Reminder> items;
  final String emptyText;

  @override
  Widget build(BuildContext context) {
    if (items.isEmpty) return Center(child: Text(emptyText));
    return ListView.separated(
      itemCount: items.length,
      separatorBuilder: (_, __) => const Divider(height: 1),
      itemBuilder: (context, i) {
        final r = items[i];
        return Dismissible(
          key: ValueKey(r.id),
          direction: DismissDirection.endToStart,
          background: Container(
              color: Colors.red, alignment: Alignment.centerRight, padding: const EdgeInsets.only(right: 16),
              child: const Icon(Icons.delete, color: Colors.white)),
          confirmDismiss: (_) => _confirmDelete(context, r),
          onDismissed: (_) => sync.deleteReminder(r).catchError((Object e) {
            if (context.mounted) showError(context, e);
          }),
          child: ListTile(
            leading: Checkbox(
              value: r.isDone,
              onChanged: (v) => sync.updateReminder(r, status: v == true ? 'done' : 'pending').catchError((Object e) {
                if (context.mounted) showError(context, e);
              }),
            ),
            title: Text(r.content, style: r.isDone ? const TextStyle(decoration: TextDecoration.lineThrough) : null),
            subtitle: Text('${kDateTimeFmt.format(r.dueAt)}  ·  ${_originLabel(r.origin)}'
                '${r.recurrence != null ? '  ·  ${r.recurrence}' : ''}'),
            trailing: r.status == 'fired' ? const Icon(Icons.notifications_active, color: Colors.orange) : null,
            onTap: () => showReminderEditor(context, sync, existing: r),
          ),
        );
      },
    );
  }

  static String _originLabel(String origin) =>
      {'device': 'por voz', 'mobile': 'desde el móvil', 'desktop': 'desde el escritorio'}[origin] ?? origin;

  static Future<bool> _confirmDelete(BuildContext context, Reminder r) async =>
      await showDialog<bool>(
        context: context,
        builder: (ctx) => AlertDialog(
          title: const Text('¿Borrar recordatorio?'),
          content: Text(r.content),
          actions: [
            TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('No')),
            FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Borrar')),
          ],
        ),
      ) ??
      false;
}

/// Historial de conversacion con busqueda.
class HistoryView extends StatefulWidget {
  const HistoryView({super.key, required this.sync, this.actions = const []});
  final FlutterSharedSyncService sync;
  final List<Widget> actions;

  @override
  State<HistoryView> createState() => HistoryViewState();
}

class HistoryViewState extends State<HistoryView> {
  final query = TextEditingController();
  Future<List<Turn>>? _future;

  @override
  void initState() {
    super.initState();
    reload();
  }

  void reload() => setState(() => _future = widget.sync.history(query: query.text));

  @override
  Widget build(BuildContext context) {
    return Column(children: [
      Padding(
        padding: const EdgeInsets.all(12),
        child: Row(children: [
          Expanded(
            child: TextField(
              controller: query,
              onSubmitted: (_) => reload(),
              decoration: const InputDecoration(prefixIcon: Icon(Icons.search), hintText: 'Buscar en el historial'),
            ),
          ),
          ...widget.actions,
        ]),
      ),
      Expanded(
        child: FutureBuilder<List<Turn>>(
          future: _future,
          builder: (context, snap) {
            if (snap.hasError) return Center(child: Text('No se pudo cargar: ${snap.error}'));
            if (!snap.hasData) return const Center(child: CircularProgressIndicator());
            final turns = snap.data!;
            if (turns.isEmpty) return const Center(child: Text('Todavía no hay conversaciones'));
            return ListView.builder(
              itemCount: turns.length,
              itemBuilder: (_, i) => ListTile(
                title: Text(turns[i].userText),
                subtitle: Text(turns[i].responseText),
                trailing: Text(kDateTimeFmt.format(turns[i].createdAt), style: Theme.of(context).textTheme.bodySmall),
              ),
            );
          },
        ),
      ),
    ]);
  }
}
