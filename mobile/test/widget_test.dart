// Қосымшаның ағыны (серверсіз бөлігі) және сандарды пішімдеу.
import 'package:flutter/material.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:dalacarbon_mobile/main.dart';
import 'package:dalacarbon_mobile/screens/assistant_screen.dart';
import 'package:dalacarbon_mobile/screens/checkout_screen.dart';
import 'package:dalacarbon_mobile/util/card.dart';
import 'package:dalacarbon_mobile/screens/login_screen.dart';
import 'package:dalacarbon_mobile/screens/splash_screen.dart';
import 'package:dalacarbon_mobile/util/format.dart';

void main() {
  setUp(() => FlutterSecureStorage.setMockInitialValues({})); // сақталған токен жоқ

  testWidgets('заставка → кіру → бос форманың қателері', (tester) async {
    await tester.pumpWidget(const DalaCarbonApp());
    expect(find.byType(SplashScreen), findsOneWidget);

    await tester.pump(const Duration(seconds: 5));
    await tester.pump(const Duration(seconds: 2));
    expect(find.byType(LoginScreen), findsOneWidget);
    expect(find.text('Қош келдіңіз!'), findsOneWidget);
    expect(find.text('Тіркелу'), findsOneWidget);

    await tester.tap(find.text('Кіру'));
    await tester.pump();
    expect(find.text('Логин немесе email өрісін толтырыңыз'), findsOneWidget);
    expect(find.text('Құпиясөзді енгізіңіз'), findsOneWidget);
  });

  test('сандар сайттағыдай пішімделеді', () {
    expect(fmtInt(38250), '38 250');
    expect(fmtInt(5000), '5 000');
    expect(fmtInt(999), '999');
    expect(money(38250), r'$38 250');
    expect(fmtNum(268.0875), '268,1');
    expect(fmtNum(0.6375, 4), '0,6375');
    expect(fmtNum(12.0), '12');
    expect(isoDate(DateTime(2026, 11, 7)), '2026-11-07');
    expect(roundHalfEven(1912.5), 1912); // сервердегі Python round() сияқты
    expect(roundHalfEven(1913.5), 1914);
    expect(roundHalfEven(10.2), 10);
  });

  test('ИИ жауабындағы **қалың** мәтін бөлінеді', () {
    final s = MiniMarkdown.spans('Табыс: **\$1 530** жылына');
    expect(s.map((e) => e.text), ['Табыс: ', '\$1 530', ' жылына']);
    expect(s[1].style?.fontWeight, FontWeight.w800);
    expect(MiniMarkdown.spans('жабылмаған **белгі').single.text, 'жабылмаған белгі');
  });

  test('карта: Luhn, түрі, мерзімі, пішімі (сайттағы checkout.js-пен бірдей)', () {
    expect(luhnOk('4242424242424242'), isTrue);
    expect(luhnOk('4242424242424241'), isFalse);
    expect(luhnOk('4242'), isFalse);
    expect(cardBrand('4242'), 'visa');
    expect(cardBrand('5555555555554444'), 'mastercard');
    expect(cardBrand('2221000000000009'), 'mastercard');
    expect(cardBrand('6200000000000005'), 'unionpay');
    expect(cardBrand('3714'), '');
    final now = DateTime(2026, 11, 30);
    expect(expiryOk('11/26', now), isTrue); // ай соңына дейін жарамды
    expect(expiryOk('10/26', now), isFalse);
    expect(expiryOk('13/27', now), isFalse);
    expect(expiryOk('04/45', now), isFalse); // 15 жылдан алыс
    expect(groupCard('4242424242424242'), '4242 4242 4242 4242');
    expect(tenge(17010), '17 010 ₸');
    expect(const PayCard(number: '4242', holder: '', expiry: '', cvvLength: 0, brand: 'visa', colors: [], flipped: false)
        .shownNumber, '4242 •••• •••• ••••');
    expect(const PayCard(number: '', last4: '4242', holder: '', expiry: '', cvvLength: 0, brand: '', colors: [], flipped: false)
        .shownNumber, '•••• •••• •••• 4242');
  });

  testWidgets('ИИ жауабы: тізім мен абзацтар', (tester) async {
    await tester.pumpWidget(const MaterialApp(
        home: Scaffold(body: MiniMarkdown('Кеңестер:\n- Жыртпай егу\n- **Жамылғы** дақыл\n\n1. Бірінші'))));
    expect(find.text('•'), findsNWidgets(2));
    expect(find.text('1.'), findsOneWidget);
    expect(find.textContaining('Жыртпай егу', findRichText: true), findsOneWidget);
  });
}
