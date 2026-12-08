// P10 - DesktopAppModule (Windows/Linux/macOS): calendario completo, historial con
// busqueda y exportacion, y panel de diagnostico en vivo (criterio 5.3).
// Reutiliza FlutterSharedSyncService y FlutterFaceMirrorWidget de la Persona 9.

import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';
import 'package:table_calendar/table_calendar.dart';

import '../shared/common_widgets.dart';
import '../shared/design_tokens.dart';
import '../shared/flutter_face_mirror_widget.dart';
import '../shared/flutter_shared_sync_service.dart';
import '../shared/models.dart';

class DesktopAppModule extends StatefulWidget {
  const DesktopAppModule({super.key, required this.sync, required this.tokens, required this.onLogout});

  final FlutterSharedSyncService sync;
  final DesignTokens tokens;
  final VoidCallback onLogout;

  @override
  State<DesktopAppModule> createState() => _DesktopAppModuleState();
}

class _DesktopAppModuleState extends State<DesktopAppModule> {
  int _section = 0;
  DateTime _focused = DateTime.now();
  DateTime _selected = DateTime.now();
  final List<LiveEvent> _log = [];
  StreamSubscription<LiveEvent>? _events;
  final _historyKey = GlobalKey<HistoryViewState>();

  @override
  void initState() {
    super.initState();
    _events = widget.sync.listenWebSocketStream().listen((e) {
      setState(() {
        _log.insert(0, e);
        if (_log.length > 500) _log.removeLast();
      });
      if (e.topic == 'reminder.fired' && mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Recordatorio: ${e.payload['content'] ?? ''}')));
      }
      if (e.topic == 'turn.created') _historyKey.currentState?.reload();
    });
  }

  @override
  void dispose() {
    _events?.cancel();
    super.dispose();
  }

  // -------------------------------------------- API del diagrama de clases
  Widget showCalendarView() => ValueListenableBuilder<List<Reminder>>(
        valueListenable: widget.sync.reminders,
        builder: (context, all, _) {
          List<Reminder> forDay(DateTime d) => all.where((r) => isSameDay(r.dueAt, d)).toList();
          return Row(children: [
            SizedBox(
              width: 420,
              child: TableCalendar<Reminder>(
                locale: 'es_MX',
                firstDay: DateTime.utc(2020, 1, 1),
                lastDay: DateTime.utc(2035, 12, 31),
                focusedDay: _focused,
                startingDayOfWeek: StartingDayOfWeek.monday,
                selectedDayPredicate: (d) => isSameDay(d, _selected),
                eventLoader: forDay,
                availableCalendarFormats: const {CalendarFormat.month: 'Mes'},
                onDaySelected: (sel, foc) => setState(() {
                  _selected = sel;
                  _focused = foc;
                }),
                onPageChanged: (foc) => _focused = foc,
              ),
            ),
            const VerticalDivider(width: 1),
            Expanded(
              child: Column(children: [
                ListTile(
                  title: Text(kDateTimeFmt.format(_selected).split(',').first,
                      style: Theme.of(context).textTheme.titleLarge),
                  trailing: FilledButton.icon(
                    onPressed: () => showReminderEditor(context, widget.sync, initialDay: _selected),
                    icon: const Icon(Icons.add),
                    label: const Text('Nuevo'),
                  ),
                ),
                Expanded(child: ReminderList(sync: widget.sync, items: forDay(_selected), emptyText: 'Nada para este día')),
              ]),
            ),
          ]);
        },
      );

  Future<File> exportConversationHistory() async {
    final csv = await widget.sync.historyCsv(query: _historyKey.currentState?.query.text);
    final dir = await getDownloadsDirectory() ?? await getApplicationDocumentsDirectory();
    final stamp = DateTime.now().toIso8601String().substring(0, 19).replaceAll(':', '-');
    final file = File(p.join(dir.path, 'historial_asistente_$stamp.csv'));
    // BOM para que Excel abra bien los acentos
    return file.writeAsString('﻿$csv');
  }

  Widget showDeviceDiagnosticsAndLogs() => Padding(
        padding: const EdgeInsets.all(16),
        child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          SizedBox(
            width: 360,
            child: Column(children: [
              FlutterFaceMirrorWidget.renderLiveState(widget.tokens, widget.sync.deviceState),
              const SizedBox(height: 12),
              FutureBuilder<List<DeviceInfo>>(
                future: widget.sync.devices(),
                builder: (_, snap) {
                  if (!snap.hasData) return const LinearProgressIndicator();
                  if (snap.data!.isEmpty) return const Text('Ningún dispositivo emparejado');
                  return Column(
                    children: snap.data!
                        .map((d) => Card(
                              child: ListTile(
                                leading: const Icon(Icons.memory),
                                title: Text(d.name),
                                subtitle: Text('Estado: ${d.lastState}\n'
                                    'Visto: ${d.lastSeenAt == null ? '-' : kDateTimeFmt.format(d.lastSeenAt!)}\n'
                                    'Versión: ${d.appVersion}'),
                                isThreeLine: true,
                              ),
                            ))
                        .toList(),
                  );
                },
              ),
            ]),
          ),
          const SizedBox(width: 16),
          Expanded(
            child: Card(
              child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                Padding(
                  padding: const EdgeInsets.all(12),
                  child: Row(children: [
                    Text('Eventos en vivo', style: Theme.of(context).textTheme.titleMedium),
                    const Spacer(),
                    Text('${_log.where((e) => e.topic == 'device.error').length} errores'),
                    IconButton(onPressed: () => setState(_log.clear), icon: const Icon(Icons.delete_sweep)),
                  ]),
                ),
                const Divider(height: 1),
                Expanded(
                  child: ListView.builder(
                    itemCount: _log.length,
                    itemBuilder: (_, i) {
                      final e = _log[i];
                      final isError = e.topic == 'device.error';
                      return ListTile(
                        dense: true,
                        leading: Icon(isError ? Icons.error : Icons.bolt,
                            color: isError ? Colors.red : widget.tokens.colorFor(e.payload['state']?.toString() ?? '')),
                        title: Text(e.topic, style: const TextStyle(fontFamily: 'monospace')),
                        subtitle: Text(e.payload.toString(), maxLines: 2, overflow: TextOverflow.ellipsis),
                        trailing: Text(kTimeFmt.format(e.receivedAt)),
                      );
                    },
                  ),
                ),
              ]),
            ),
          ),
        ]),
      );

  // ---------------------------------------------------------------- UI
  @override
  Widget build(BuildContext context) {
    final sections = [
      LiveAssistantPanel(sync: widget.sync, tokens: widget.tokens),
      showCalendarView(),
      HistoryView(key: _historyKey, sync: widget.sync, actions: [
        const SizedBox(width: 8),
        FilledButton.icon(
          onPressed: () async {
            try {
              final file = await exportConversationHistory();
              if (context.mounted) {
                ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Exportado a ${file.path}')));
              }
            } catch (e) {
              if (context.mounted) showError(context, e);
            }
          },
          icon: const Icon(Icons.download),
          label: const Text('Exportar CSV'),
        ),
      ]),
      showDeviceDiagnosticsAndLogs(),
    ];
    return Scaffold(
      body: Row(children: [
        NavigationRail(
          selectedIndex: _section,
          onDestinationSelected: (i) => setState(() => _section = i),
          labelType: NavigationRailLabelType.all,
          trailing: Expanded(
            child: Align(
              alignment: Alignment.bottomCenter,
              child: Padding(
                padding: const EdgeInsets.only(bottom: 16),
                child: IconButton(tooltip: 'Cerrar sesión', onPressed: widget.onLogout, icon: const Icon(Icons.logout)),
              ),
            ),
          ),
          destinations: const [
            NavigationRailDestination(icon: Icon(Icons.face), label: Text('Asistente')),
            NavigationRailDestination(icon: Icon(Icons.calendar_month), label: Text('Calendario')),
            NavigationRailDestination(icon: Icon(Icons.history), label: Text('Historial')),
            NavigationRailDestination(icon: Icon(Icons.monitor_heart), label: Text('Diagnóstico')),
          ],
        ),
        const VerticalDivider(width: 1),
        Expanded(child: sections[_section]),
      ]),
    );
  }
}
