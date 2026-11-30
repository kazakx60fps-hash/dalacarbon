// Банк картасын тексеру (сайттағы checkout.js-пен бірдей ережелер). Карта деректері телефоннан шықпайды.

String onlyDigits(String s) => s.replaceAll(RegExp(r'\D'), '');

/// 'visa' | 'mastercard' | 'unionpay' | ''
String cardBrand(String digits) {
  if (digits.startsWith('4')) return 'visa';
  if (RegExp(r'^(5[1-5]|2(2[2-9][1-9]|2[3-9]\d|[3-6]\d\d|7[01]\d|720))').hasMatch(digits)) return 'mastercard';
  if (digits.startsWith('62')) return 'unionpay';
  return '';
}

const cardBrandLabel = {'visa': 'VISA', 'mastercard': 'Mastercard', 'unionpay': 'UnionPay'};

bool luhnOk(String digits) {
  if (digits.length < 13) return false;
  var sum = 0;
  for (var i = 0; i < digits.length; i++) {
    var x = int.parse(digits[digits.length - 1 - i]);
    if (i.isOdd) {
      x *= 2;
      if (x > 9) x -= 9;
    }
    sum += x;
  }
  return sum % 10 == 0;
}

/// «АА/ЖЖ»: ай 01–12, айдың соңына дейін жарамды, 15 жылдан алыс емес.
bool expiryOk(String v, [DateTime? now]) {
  final m = RegExp(r'^(\d{2})/(\d{2})$').firstMatch(v);
  if (m == null) return false;
  final mm = int.parse(m.group(1)!), yy = 2000 + int.parse(m.group(2)!);
  if (mm < 1 || mm > 12) return false;
  final t = now ?? DateTime.now();
  final end = DateTime(yy, mm + 1, 0, 23, 59);
  return !end.isBefore(t) && yy <= t.year + 15;
}

/// «4242424242424242» → «4242 4242 4242 4242»
String groupCard(String digits) =>
    digits.replaceAllMapped(RegExp(r'(\d{4})(?=\d)'), (m) => '${m.group(1)} ');

final holderPattern = RegExp(r"^[A-Za-zА-Яа-яЁёӘәҒғҚқҢңӨөҰұҮүҺһІі .'-]{2,60}$");

String tenge(num n) {
  final s = n.round().toString();
  final b = StringBuffer();
  for (var i = 0; i < s.length; i++) {
    if (i > 0 && (s.length - i) % 3 == 0) b.write(' ');
    b.write(s[i]);
  }
  return '$b ₸';
}
