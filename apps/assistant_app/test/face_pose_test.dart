import 'package:assistant_app/shared/design_tokens.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  const a = FacePose(
      eyeOpen: 0.4, eyeScale: 1, pupilDx: 0, pupilDy: 0.25, browRaise: 0, browAngle: 0, browAsym: 0,
      mouthCurve: 0.15, mouthOpen: 0, mouthWidth: 0.3, color: Color(0xFF64748B));
  const b = FacePose(
      eyeOpen: 1.0, eyeScale: 1.05, pupilDx: 0, pupilDy: 0, browRaise: 0.35, browAngle: 0, browAsym: 0,
      mouthCurve: 0.25, mouthOpen: 0.05, mouthWidth: 0.28, color: Color(0xFF3B82F6));

  test('interpolacion igual que en Python (extremos y punto medio)', () {
    expect(FacePose.lerp(a, b, 0).eyeOpen, closeTo(0.4, 1e-9));
    expect(FacePose.lerp(a, b, 1).eyeOpen, closeTo(1.0, 1e-9));
    final mid = FacePose.lerp(a, b, 0.5).eyeOpen;
    expect(mid > 0.4 && mid < 1.0, isTrue);
  });
}
