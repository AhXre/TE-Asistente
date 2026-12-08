// P9 - Design tokens compartidos (mismo JSON que la cara del dispositivo).
// Fuente: shared/design-tokens/tokens.json (copiado a assets/ por tools/sync_tokens.py).

import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart' show rootBundle;

const List<String> kStates = [
  'ESPERA',
  'ESCUCHA',
  'PROCESAMIENTO',
  'EJECUCION',
  'RESPUESTA',
  'NOTIFICACION',
  'ERROR',
];

class FacePose {
  final double eyeOpen, eyeScale, pupilDx, pupilDy, browRaise, browAngle, browAsym;
  final double mouthCurve, mouthOpen, mouthWidth;
  final Color color;

  const FacePose({
    required this.eyeOpen,
    required this.eyeScale,
    required this.pupilDx,
    required this.pupilDy,
    required this.browRaise,
    required this.browAngle,
    required this.browAsym,
    required this.mouthCurve,
    required this.mouthOpen,
    required this.mouthWidth,
    required this.color,
  });

  factory FacePose.fromJson(Map<String, dynamic> j, Color color) => FacePose(
        eyeOpen: (j['eye_open'] as num).toDouble(),
        eyeScale: (j['eye_scale'] as num).toDouble(),
        pupilDx: (j['pupil_dx'] as num).toDouble(),
        pupilDy: (j['pupil_dy'] as num).toDouble(),
        browRaise: (j['brow_raise'] as num).toDouble(),
        browAngle: (j['brow_angle'] as num).toDouble(),
        browAsym: (j['brow_asym'] as num).toDouble(),
        mouthCurve: (j['mouth_curve'] as num).toDouble(),
        mouthOpen: (j['mouth_open'] as num).toDouble(),
        mouthWidth: (j['mouth_width'] as num).toDouble(),
        color: color,
      );

  /// Interpolacion con smoothstep, igual que FaceInterpolator en Python.
  static FacePose lerp(FacePose a, FacePose b, double p) {
    final t = p.clamp(0.0, 1.0);
    final k = t * t * (3 - 2 * t);
    double l(double x, double y) => x + (y - x) * k;
    return FacePose(
      eyeOpen: l(a.eyeOpen, b.eyeOpen),
      eyeScale: l(a.eyeScale, b.eyeScale),
      pupilDx: l(a.pupilDx, b.pupilDx),
      pupilDy: l(a.pupilDy, b.pupilDy),
      browRaise: l(a.browRaise, b.browRaise),
      browAngle: l(a.browAngle, b.browAngle),
      browAsym: l(a.browAsym, b.browAsym),
      mouthCurve: l(a.mouthCurve, b.mouthCurve),
      mouthOpen: l(a.mouthOpen, b.mouthOpen),
      mouthWidth: l(a.mouthWidth, b.mouthWidth),
      color: Color.lerp(a.color, b.color, k)!,
    );
  }
}

class DesignTokens {
  final Color background, face, pupil;
  final Map<String, Color> stateColors;
  final Map<String, String> stateLabels;
  final Map<String, FacePose> poses;
  final int transitionMs;

  DesignTokens._(this.background, this.face, this.pupil, this.stateColors, this.stateLabels, this.poses,
      this.transitionMs);

  static Color hex(String v) => Color(int.parse('FF${v.replaceAll('#', '')}', radix: 16));

  static Future<DesignTokens> load() async {
    final raw = jsonDecode(await rootBundle.loadString('assets/tokens.json')) as Map<String, dynamic>;
    final colors = (raw['state_colors'] as Map<String, dynamic>).map((k, v) => MapEntry(k, hex(v as String)));
    final labels = (raw['state_labels'] as Map<String, dynamic>).map((k, v) => MapEntry(k, v as String));
    final shapes = raw['eye_shapes'] as Map<String, dynamic>;
    final poses = <String, FacePose>{
      for (final s in kStates) s: FacePose.fromJson(shapes[s] as Map<String, dynamic>, colors[s]!),
    };
    final timings = raw['animation_timings'] as Map<String, dynamic>;
    return DesignTokens._(hex(raw['background'] as String), hex(raw['face'] as String), hex(raw['pupil'] as String),
        colors, labels, poses, (timings['transition_ms'] as num).toInt());
  }

  Color colorFor(String state) => stateColors[state] ?? stateColors['ESPERA']!;
  String labelFor(String state) => stateLabels[state] ?? state;

  ThemeData theme(Brightness brightness) => ThemeData(
        useMaterial3: true,
        brightness: brightness,
        colorSchemeSeed: stateColors['ESCUCHA'],
        fontFamily: 'Roboto',
      );
}
