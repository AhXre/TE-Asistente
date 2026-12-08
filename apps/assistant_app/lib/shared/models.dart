// P9 - Modelos compartidos: espejo de los DTOs de device/contracts.py y del backend.

class Reminder {
  final String id;
  final String content;
  final DateTime dueAt;
  final String? recurrence;
  final String status; // pending | fired | snoozed | done
  final String origin; // device | mobile | desktop
  final int version;
  final DateTime? deletedAt;

  const Reminder({
    required this.id,
    required this.content,
    required this.dueAt,
    this.recurrence,
    this.status = 'pending',
    this.origin = 'mobile',
    this.version = 0,
    this.deletedAt,
  });

  factory Reminder.fromJson(Map<String, dynamic> j) => Reminder(
        id: j['id'] as String,
        content: j['content'] as String,
        dueAt: DateTime.parse(j['due_at'] as String).toLocal(),
        recurrence: j['recurrence'] as String?,
        status: (j['status'] as String?) ?? 'pending',
        origin: (j['origin'] as String?) ?? 'device',
        version: (j['version'] as num?)?.toInt() ?? 0,
        deletedAt: j['deleted_at'] == null ? null : DateTime.parse(j['deleted_at'] as String),
      );

  Map<String, dynamic> toJson() => {
        'id': id,
        'content': content,
        'due_at': dueAt.toUtc().toIso8601String(),
        'recurrence': recurrence,
        'status': status,
        'origin': origin,
        'version': version,
        'deleted_at': deletedAt?.toUtc().toIso8601String(),
      };

  bool get isDone => status == 'done';
}

class Turn {
  final String id;
  final String userText;
  final String intent;
  final String responseText;
  final DateTime createdAt;

  const Turn(this.id, this.userText, this.intent, this.responseText, this.createdAt);

  factory Turn.fromJson(Map<String, dynamic> j) => Turn(
        j['id'] as String,
        j['user_text'] as String,
        j['intent'] as String,
        j['response_text'] as String,
        DateTime.parse(j['created_at'] as String).toLocal(),
      );
}

class DeviceInfo {
  final String id;
  final String name;
  final String lastState;
  final DateTime? lastSeenAt;
  final String appVersion;

  const DeviceInfo(this.id, this.name, this.lastState, this.lastSeenAt, this.appVersion);

  factory DeviceInfo.fromJson(Map<String, dynamic> j) => DeviceInfo(
        j['id'] as String,
        j['name'] as String,
        j['last_state'] as String,
        j['last_seen_at'] == null ? null : DateTime.parse(j['last_seen_at'] as String).toLocal(),
        (j['app_version'] as String?) ?? '',
      );
}

/// Evento recibido por WebSocket: {"topic": ..., "payload": {...}}
class LiveEvent {
  final String topic;
  final Map<String, dynamic> payload;
  final DateTime receivedAt;

  LiveEvent(this.topic, this.payload) : receivedAt = DateTime.now();
}
