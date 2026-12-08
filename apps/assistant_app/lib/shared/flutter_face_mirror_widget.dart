// P9 - FlutterFaceMirrorWidget: la misma cara del dispositivo, dibujada en las apps.
// Usa los mismos tokens y la misma geometria que device/expression/renderer.py,
// y anima la transicion entre estados en transition_ms (criterio 1.3).

import 'dart:math' as math;

import 'package:flutter/material.dart';

import 'design_tokens.dart';

class FlutterFaceMirrorWidget extends StatefulWidget {
  const FlutterFaceMirrorWidget({super.key, required this.tokens, required this.state, this.showLabel = true});

  final DesignTokens tokens;
  final String state;
  final bool showLabel;

  /// Nombre del metodo en el diagrama de clases.
  static Widget renderLiveState(DesignTokens tokens, ValueNotifier<String> state) => ValueListenableBuilder<String>(
        valueListenable: state,
        builder: (_, value, __) => FlutterFaceMirrorWidget(tokens: tokens, state: value),
      );

  @override
  State<FlutterFaceMirrorWidget> createState() => _FaceState();
}

class _FaceState extends State<FlutterFaceMirrorWidget> with TickerProviderStateMixin {
  late final AnimationController _transition;
  late final AnimationController _loop;
  late FacePose _from;
  late FacePose _to;

  @override
  void initState() {
    super.initState();
    _from = _to = _poseFor(widget.state);
    _transition = AnimationController(vsync: this, duration: Duration(milliseconds: widget.tokens.transitionMs))
      ..value = 1;
    _loop = AnimationController(vsync: this, duration: const Duration(seconds: 4))..repeat();
  }

  FacePose _poseFor(String s) => widget.tokens.poses[s] ?? widget.tokens.poses['ESPERA']!;

  @override
  void didUpdateWidget(covariant FlutterFaceMirrorWidget old) {
    super.didUpdateWidget(old);
    if (old.state != widget.state) {
      _from = FacePose.lerp(_from, _to, _transition.value); // parte de la pose visible
      _to = _poseFor(widget.state);
      _transition.forward(from: 0);
    }
  }

  @override
  void dispose() {
    _transition.dispose();
    _loop.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: Listenable.merge([_transition, _loop]),
      builder: (context, _) {
        final pose = FacePose.lerp(_from, _to, _transition.value);
        return Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            AspectRatio(
              aspectRatio: 5 / 3,
              child: CustomPaint(
                painter: _FacePainter(widget.tokens, pose, widget.state, _loop.value),
              ),
            ),
            if (widget.showLabel)
              Padding(
                padding: const EdgeInsets.only(top: 8),
                child: Chip(
                  avatar: CircleAvatar(backgroundColor: pose.color, radius: 6),
                  label: Text(widget.tokens.labelFor(widget.state)),
                ),
              ),
          ],
        );
      },
    );
  }
}

class _FacePainter extends CustomPainter {
  _FacePainter(this.tokens, this.pose, this.state, this.t);

  final DesignTokens tokens;
  final FacePose pose;
  final String state;
  final double t; // 0..1 ciclo de 4 s para parpadeo, puntos y campana

  @override
  void paint(Canvas canvas, Size size) {
    final u = math.min(size.width, size.height) / 480.0;
    final cx = size.width / 2, cy = size.height * 0.37;
    final rr = RRect.fromRectAndRadius(Offset.zero & size, Radius.circular(24 * u));
    canvas.drawRRect(rr, Paint()..color = tokens.background);
    canvas.drawCircle(Offset(cx, size.height * 0.44), math.min(size.width, size.height) * 0.46,
        Paint()..color = pose.color.withOpacity(0.16));

    final face = Paint()..color = tokens.face;
    // Ojos
    final blink = (state == 'ESPERA' || state == 'ESCUCHA' || state == 'RESPUESTA') && (t % 1.0) > 0.965 ? 0.1 : 1.0;
    final ew = 70 * u * pose.eyeScale, ehMax = 92 * u * pose.eyeScale;
    final eh = math.max(6 * u, ehMax * pose.eyeOpen * blink);
    for (final side in [-1.0, 1.0]) {
      final ex = cx + side * 105 * u;
      final rect = Rect.fromCenter(center: Offset(ex, cy), width: ew, height: eh);
      canvas.drawRRect(RRect.fromRectAndRadius(rect, Radius.circular(math.min(ew, eh) / 2)), face);
      if (eh > 18 * u) {
        final pr = 17 * u * pose.eyeScale;
        final px = ex + pose.pupilDx * (ew / 2 - pr - 4 * u);
        final py = cy + pose.pupilDy * math.max(0.0, eh / 2 - pr - 4 * u);
        canvas.drawCircle(Offset(px, py), pr, Paint()..color = tokens.pupil);
        canvas.drawCircle(Offset(px + pr * 0.35, py - pr * 0.35), math.max(2.0, pr * 0.28), face);
      }
      // Cejas
      final browEh = ehMax * math.max(0.4, pose.eyeOpen);
      final by = cy - browEh / 2 - 22 * u - pose.browRaise * 24 * u;
      final angle = pose.browAngle * side + pose.browAsym * (side > 0 ? 1.0 : -0.6);
      final dx = 34 * u, dy = angle * 20 * u;
      final extra = side > 0 ? -pose.browAsym * 14 * u : 0.0;
      canvas.drawLine(Offset(ex - dx, by + dy + extra), Offset(ex + dx, by - dy + extra),
          Paint()
            ..color = tokens.face
            ..strokeWidth = math.max(3.0, 9 * u)
            ..strokeCap = StrokeCap.round);
    }
    // Boca
    final my = cy + 120 * u;
    final width = 300 * u * pose.mouthWidth;
    final curve = pose.mouthCurve * 38 * u;
    final opening = pose.mouthOpen * 46 * u;
    final top = Path(), bottom = <Offset>[];
    for (var i = 0; i <= 24; i++) {
      final x = -width / 2 + width * i / 24;
      final k = width == 0 ? 0.0 : 1 - math.pow(2 * x / width, 2).toDouble();
      var y = my + curve * k;
      if (pose.browAsym > 0.2) y += math.sin(i / 24 * math.pi * 3) * 5 * u * pose.browAsym;
      final pt = Offset(cx + x, y - opening * k * 0.35);
      if (i == 0) {
        top.moveTo(pt.dx, pt.dy);
      } else {
        top.lineTo(pt.dx, pt.dy);
      }
      bottom.add(Offset(cx + x, y + opening * k));
    }
    if (opening > 3 * u) {
      for (final pt in bottom.reversed) {
        top.lineTo(pt.dx, pt.dy);
      }
      top.close();
      canvas.drawPath(top, face);
    } else {
      canvas.drawPath(top, Paint()
        ..color = tokens.face
        ..style = PaintingStyle.stroke
        ..strokeWidth = math.max(3.0, 8 * u)
        ..strokeCap = StrokeCap.round);
    }
    _overlay(canvas, size, u, cx, cy);
    canvas.drawRect(Rect.fromLTWH(0, size.height - 8 * u, size.width, 8 * u), Paint()..color = pose.color);
  }

  void _overlay(Canvas canvas, Size size, double u, double cx, double cy) {
    final paint = Paint()..color = pose.color;
    switch (state) {
      case 'ESCUCHA':
        for (var i = 0; i < 15; i++) {
          final h = (8 + 40 * (0.5 + 0.5 * math.sin(t * 2 * math.pi * 3 + i * 0.8))) * u;
          final x = cx - 15 * 9 * u + i * 18 * u;
          canvas.drawRRect(
              RRect.fromRectAndRadius(Rect.fromCenter(center: Offset(x, size.height * 0.86), width: 10 * u, height: h),
                  Radius.circular(5 * u)),
              paint);
        }
        break;
      case 'PROCESAMIENTO':
        for (var i = 0; i < 3; i++) {
          final a = t * 2 * math.pi * 3.6 + i * 2 * math.pi / 3;
          canvas.drawCircle(Offset(cx + math.cos(a) * 40 * u, cy - 150 * u + math.sin(a) * 14 * u), (7 + 3 * i) * u, paint);
        }
        break;
      case 'EJECUCION':
        final progress = (t * 3.3) % 1.0;
        canvas.drawRRect(
            RRect.fromRectAndRadius(Rect.fromLTWH(cx - 120 * u, size.height * 0.86, 240 * u * progress, 10 * u),
                Radius.circular(5 * u)),
            paint);
        break;
      case 'NOTIFICACION':
        final swing = math.sin(t * 2 * math.pi * 6) * 0.25;
        canvas.save();
        canvas.translate(size.width - 70 * u, 70 * u);
        canvas.rotate(swing);
        final r = 30 * u;
        canvas.drawPath(
            Path()
              ..moveTo(-r * 0.8, r * 0.6)
              ..lineTo(-r * 0.6, -r * 0.4)
              ..lineTo(0, -r * 0.95)
              ..lineTo(r * 0.6, -r * 0.4)
              ..lineTo(r * 0.8, r * 0.6)
              ..close(),
            paint);
        canvas.drawCircle(Offset(0, r * 0.85), 6 * u, paint);
        canvas.restore();
        break;
      case 'ERROR':
        final tp = TextPainter(
          text: TextSpan(text: '?', style: TextStyle(color: pose.color, fontSize: 64 * u, fontWeight: FontWeight.bold)),
          textDirection: TextDirection.ltr,
        )..layout();
        tp.paint(canvas, Offset(cx + 170 * u, cy - 150 * u));
        break;
    }
  }

  @override
  bool shouldRepaint(covariant _FacePainter old) => true;
}
