// Тариф және төлем (ДЕМО): сайттағы «шыны» төлем терезесінің телефондағы нұсқасы.
// Карта нөмірі мен CVV телефоннан шықпайды — серверге тек карта түрі мен соңғы 4 саны жіберіледі.
import 'dart:async';
import 'dart:math' as math;
import 'dart:ui' show FontFeature, ImageFilter;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../api/api.dart';
import '../state/app_state.dart';
import '../theme.dart';
import '../util/card.dart';
import '../widgets/ui.dart';

enum _Phase { form, processing, done }

const _skins = {
  'steppe': [Color(0xFF3E9B6C), Dc.green, Color(0xFF0A3327)],
  'gold': [Color(0xFFF3C870), Dc.gold, Color(0xFF95601A)],
  'clay': [Color(0xFFF08A66), Color(0xFFD4553C), Color(0xFF9F3322)],
  'night': [Color(0xFF3A4A44), Color(0xFF16231E), Color(0xFF070D0B)],
};
const _paidSkin = [Color(0xFF6FD69B), Color(0xFF2F9963), Color(0xFF145C3C)];

class CheckoutScreen extends StatefulWidget {
  const CheckoutScreen({super.key});

  @override
  State<CheckoutScreen> createState() => _CheckoutScreenState();
}

class _CheckoutScreenState extends State<CheckoutScreen> {
  Json? _billing;
  String? _loadError;
  Json? _quote;
  bool _quoting = false;
  Timer? _debounce;
  int _seq = 0;

  String _plan = 'pro';
  String _period = 'month';
  final Map<String, int> _addons = {'soil': 0, 'verify': 0};
  String _appliedPromo = '';

  final _holder = TextEditingController();
  final _number = TextEditingController();
  final _exp = TextEditingController();
  final _cvv = TextEditingController();
  final _promo = TextEditingController();
  final _cvvFocus = FocusNode();
  bool _flipped = false;
  String _skin = 'steppe';
  bool _emailReceipt = true;
  Map<String, String> _errors = {};
  String? _payError;

  _Phase _phase = _Phase.form;
  Json? _receipt;

  @override
  void initState() {
    super.initState();
    for (final c in [_holder, _number, _exp, _cvv]) {
      c.addListener(() => setState(() {}));
    }
    _cvvFocus.addListener(() => setState(() => _flipped = _cvvFocus.hasFocus));
    _load();
  }

  @override
  void dispose() {
    _debounce?.cancel();
    for (final c in [_holder, _number, _exp, _cvv, _promo]) {
      c.dispose();
    }
    _cvvFocus.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    setState(() => _loadError = null);
    try {
      final b = await Api.instance.billing();
      if (!mounted) return;
      setState(() => _billing = b);
      await _requote();
    } on ApiException catch (e) {
      if (mounted) setState(() => _loadError = e.message);
    }
  }

  Json get _quoteBody => {'plan': _plan, 'period': _period, 'addons': _addons, 'promo': _appliedPromo};

  Future<void> _requote() async {
    final seq = ++_seq;
    setState(() => _quoting = true);
    try {
      final q = await Api.instance.billingQuote(_quoteBody);
      if (!mounted || seq != _seq) return;
      setState(() {
        _quote = q;
        _appliedPromo = (q['promo'] as String?) ?? '';
      });
    } on ApiException catch (e) {
      if (!mounted || seq != _seq) return;
      if (e.errors['promo'] != null) {
        setState(() {
          _errors = {..._errors, 'promo': e.errors['promo']!};
          _appliedPromo = '';
        });
        return _requote();
      }
      setState(() => _payError = e.message);
    } finally {
      if (mounted && seq == _seq) setState(() => _quoting = false);
    }
  }

  void _requoteSoon() {
    _debounce?.cancel();
    _debounce = Timer(const Duration(milliseconds: 150), _requote);
  }

  void _applyPromo() {
    FocusScope.of(context).unfocus();
    setState(() {
      _errors.remove('promo');
      _appliedPromo = _promo.text.trim().toUpperCase();
    });
    _requote();
  }

  String get _digits => onlyDigits(_number.text);
  String get _brand => cardBrand(_digits);

  bool get _filled =>
      _holder.text.trim().isNotEmpty && _digits.length >= 13 && _exp.text.length == 5 && _cvv.text.length == 3;

  bool _validate() {
    final e = <String, String>{};
    if (!holderPattern.hasMatch(_holder.text.trim())) e['holder'] = 'Карта иесінің атын жазыңыз';
    if (_brand.isEmpty) {
      e['card_number'] = 'Visa, Mastercard немесе UnionPay картасы керек';
    } else if (!luhnOk(_digits)) {
      e['card_number'] = 'Карта нөмірі қате';
    }
    if (!expiryOk(_exp.text)) e['exp'] = 'Мерзімі қате немесе өтіп кеткен';
    if (!RegExp(r'^\d{3}$').hasMatch(_cvv.text)) e['cvv'] = '3 сан';
    setState(() => _errors = e);
    return e.isEmpty;
  }

  Future<void> _pay() async {
    FocusScope.of(context).unfocus();
    setState(() => _payError = null);
    if (_quote == null || !_validate()) return;
    setState(() {
      _flipped = false;
      _phase = _Phase.processing;
    });
    final body = {
      ..._quoteBody,
      'holder': _holder.text.trim(),
      'card_brand': _brand,
      'card_last4': _digits.substring(_digits.length - 4),
      'expected_total': _quote!['total'],
      'email_receipt': _emailReceipt,
    };
    try {
      final results = await Future.wait([
        Api.instance.billingPay(body),
        Future<void>.delayed(const Duration(milliseconds: 1900)),
      ]);
      final res = results.first as Json;
      if (!mounted) return;
      setState(() {
        _receipt = res['receipt'] as Json;
        _billing = res['billing'] as Json? ?? _billing;
        _phase = _Phase.done;
      });
      if (res['billing'] is Json) AppState.i.setBilling(res['billing'] as Json);
      _number.clear();
      _exp.clear();
      _cvv.clear();
    } on ApiException catch (e) {
      if (!mounted) return;
      setState(() {
        _phase = _Phase.form;
        _payError = e.message;
        _errors = {..._errors, ...e.errors};
      });
      if (e.status == 409) _requote();
    }
  }

  void _again() => setState(() {
        _phase = _Phase.form;
        _receipt = null;
      });

  // ---------------- UI ----------------

  @override
  Widget build(BuildContext context) {
    final b = _billing;
    return PopScope(
      canPop: _phase != _Phase.processing, // өңделіп жатқанда шықпайды
      child: Scaffold(
        backgroundColor: Dc.paper,
        appBar: AppBar(
          backgroundColor: Dc.paper,
          surfaceTintColor: Colors.transparent,
          title: const Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text('Тариф және төлем', style: TextStyle(fontWeight: FontWeight.w800, fontSize: 17)),
            Row(children: [
              Icon(Icons.lock_rounded, size: 12, color: Dc.green2),
              SizedBox(width: 4),
              Flexible(
                child: Text('ДЕМО · карта деректері серверге жіберілмейді',
                    overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: 11.5, color: Dc.muted)),
              ),
            ]),
          ]),
        ),
        body: b == null
            ? (_loadError != null
                ? LoadError(message: _loadError!, onRetry: _load)
                : const Center(child: CircularProgressIndicator(color: Dc.green)))
            : Stack(children: [
                Positioned.fill(child: _form(b)),
                if (_phase != _Phase.form) Positioned.fill(child: _overlay()),
              ]),
      ),
    );
  }

  Widget _form(Json b) {
    final current = b['current'] as Json?;
    final plans = (b['plans'] as List).cast<Json>().where((p) => (p['price'] as num) > 0).toList();
    final addons = (b['addons'] as List).cast<Json>();
    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 4, 16, 28),
      children: [
        _currentBanner(b['current_plan'] as String, current),
        const SizedBox(height: 16),
        Center(
          child: GestureDetector(
            onTap: () => setState(() => _flipped = !_flipped),
            child: PayCard(
              number: _digits,
              holder: _holder.text,
              expiry: _exp.text,
              cvvLength: _cvv.text.length,
              brand: _brand,
              colors: _skins[_skin]!,
              flipped: _flipped,
            ),
          ),
        ),
        const SizedBox(height: 12),
        Row(mainAxisAlignment: MainAxisAlignment.center, children: [
          for (final s in _skins.entries)
            GestureDetector(
              onTap: () => setState(() => _skin = s.key),
              child: AnimatedContainer(
                duration: const Duration(milliseconds: 250),
                margin: const EdgeInsets.symmetric(horizontal: 6),
                width: 28,
                height: 28,
                decoration: BoxDecoration(
                  shape: BoxShape.circle,
                  gradient: LinearGradient(colors: [s.value.first, s.value.last]),
                  border: Border.all(color: Colors.white, width: 2),
                  boxShadow: [
                    if (_skin == s.key) const BoxShadow(color: Dc.ink, spreadRadius: 2),
                    BoxShadow(color: Colors.black.withValues(alpha: 0.2), blurRadius: 6, offset: const Offset(0, 3)),
                  ],
                ),
              ),
            ),
        ]),
        const SizedBox(height: 6),
        const Text('Сынақ картасы: 4242 4242 4242 4242, кез келген болашақ мерзім мен CVV',
            textAlign: TextAlign.center, style: TextStyle(fontSize: 11.5, color: Dc.muted)),
        const SizedBox(height: 18),

        // ── Тапсырыс ──
        Panel(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            const SectionTitle('Тапсырыс'),
            const SizedBox(height: 12),
            Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
              for (var i = 0; i < plans.length; i++) ...[
                if (i > 0) const SizedBox(width: 10),
                Expanded(child: _planTile(plans[i])),
              ],
            ]),
            const SizedBox(height: 12),
            _periodSwitch(),
            const SizedBox(height: 6),
            for (final a in addons) _addonRow(a),
            const SizedBox(height: 10),
            Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Expanded(
                child: TextField(
                  key: const Key('co-promo'),
                  controller: _promo,
                  textCapitalization: TextCapitalization.characters,
                  onSubmitted: (_) => _applyPromo(),
                  decoration: InputDecoration(
                    hintText: 'Промокод',
                    prefixIcon: Icon(Icons.sell_outlined, color: _appliedPromo.isNotEmpty ? Dc.green2 : Dc.muted),
                    errorText: _errors['promo'],
                    isDense: true,
                  ),
                ),
              ),
              const SizedBox(width: 8),
              Padding(
                padding: const EdgeInsets.only(top: 4),
                child: FilledButton.tonal(onPressed: _applyPromo, child: const Text('Қолдану')),
              ),
            ]),
            const SizedBox(height: 12),
            _summary(),
          ]),
        ),
        const SizedBox(height: 14),

        // ── Карта деректері ──
        Panel(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            const SectionTitle('Төлем деректері'),
            const SizedBox(height: 12),
            _field(_holder, 'Карта иесі', 'AIGERIM SEITOVA', 'holder',
                caps: TextCapitalization.words, formatters: [LengthLimitingTextInputFormatter(60)]),
            const SizedBox(height: 10),
            _field(_number, 'Карта нөмірі', '0000 0000 0000 0000', 'card_number',
                keyboard: TextInputType.number,
                formatters: [_CardNumberFormatter()],
                suffix: _brand.isEmpty
                    ? null
                    : Padding(
                        padding: const EdgeInsets.only(right: 12),
                        child: Text(cardBrandLabel[_brand]!,
                            style: const TextStyle(fontWeight: FontWeight.w800, color: Dc.ink, fontSize: 12)),
                      )),
            const SizedBox(height: 10),
            Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Expanded(
                child: _field(_exp, 'Мерзімі', 'АА/ЖЖ', 'exp',
                    keyboard: TextInputType.number, formatters: [_ExpiryFormatter()]),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: _field(_cvv, 'CVV', '•••', 'cvv',
                    keyboard: TextInputType.number,
                    obscure: true,
                    focus: _cvvFocus,
                    formatters: [FilteringTextInputFormatter.digitsOnly, LengthLimitingTextInputFormatter(3)]),
              ),
            ]),
            SwitchListTile(
              contentPadding: EdgeInsets.zero,
              activeThumbColor: Colors.white,
              activeTrackColor: Dc.green2,
              value: _emailReceipt,
              onChanged: (v) => setState(() => _emailReceipt = v),
              title: const Text('Түбіртекті email-ге жіберу', style: TextStyle(fontWeight: FontWeight.w700, fontSize: 14)),
            ),
            if (_payError != null)
              Container(
                width: double.infinity,
                margin: const EdgeInsets.only(bottom: 10),
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(color: const Color(0xFFFDF0EE), borderRadius: BorderRadius.circular(12)),
                child: Text(_payError!, style: const TextStyle(color: Dc.danger)),
              ),
            SizedBox(
              width: double.infinity,
              height: 54,
              child: FilledButton.icon(
                key: const Key('co-pay'),
                style: FilledButton.styleFrom(
                  backgroundColor: Dc.ink,
                  disabledBackgroundColor: Dc.ink.withValues(alpha: 0.35),
                  shape: const StadiumBorder(),
                ),
                onPressed: _quote != null && _filled && !_quoting ? _pay : null,
                icon: const Icon(Icons.lock_rounded, size: 18, color: Colors.white),
                label: Text(_quote == null ? 'Төлеу' : 'Төлеу ${tenge(_quote!['total'] as num)}',
                    style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 15, color: Colors.white)),
              ),
            ),
          ]),
        ),
        if ((_billing?['history'] as List?)?.isNotEmpty ?? false) ...[
          const SizedBox(height: 14),
          _history(),
        ],
      ],
    );
  }

  Widget _currentBanner(String plan, Json? current) {
    return Container(
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        gradient: const LinearGradient(colors: [Color(0xFF1E6A4C), Dc.green]),
        borderRadius: BorderRadius.circular(18),
      ),
      child: Row(children: [
        const CircleAvatar(backgroundColor: Color(0x29FFFFFF), child: Icon(Icons.workspace_premium_rounded, color: Dc.goldHi)),
        const SizedBox(width: 12),
        Expanded(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text('Ағымдағы тариф: $plan',
                style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w800, fontSize: 15)),
            Text(current == null ? 'Тегін нұсқа' : '${current['valid_until']} дейін белсенді',
                style: TextStyle(color: Colors.white.withValues(alpha: 0.75), fontSize: 12.5)),
          ]),
        ),
      ]),
    );
  }

  Widget _planTile(Json p) {
    final on = _plan == p['key'];
    return GestureDetector(
      onTap: () {
        setState(() => _plan = p['key'] as String);
        _requoteSoon();
      },
      child: AnimatedContainer(
        duration: const Duration(milliseconds: 250),
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(
          color: on ? Colors.white : Dc.input,
          borderRadius: BorderRadius.circular(16),
          border: Border.all(color: on ? Dc.green2 : Dc.line, width: 1.6),
          boxShadow: on ? [BoxShadow(color: Dc.green.withValues(alpha: 0.18), blurRadius: 16, offset: const Offset(0, 8))] : null,
        ),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [
            Expanded(child: Text(p['name'] as String, style: const TextStyle(fontWeight: FontWeight.w800))),
            if (p['popular'] == true)
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 2),
                decoration: BoxDecoration(color: Dc.gold, borderRadius: BorderRadius.circular(99)),
                child: const Text('Танымал', style: TextStyle(fontSize: 10, fontWeight: FontWeight.w800, color: Dc.ink)),
              ),
          ]),
          const SizedBox(height: 4),
          Text.rich(TextSpan(children: [
            TextSpan(text: tenge(p['price'] as num), style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w900)),
            const TextSpan(text: ' /ай', style: TextStyle(fontSize: 11.5, color: Dc.muted)),
          ])),
          const SizedBox(height: 2),
          Text(((p['features'] as List).take(2)).join(' · '),
              maxLines: 2, overflow: TextOverflow.ellipsis, style: const TextStyle(fontSize: 11, color: Dc.muted)),
        ]),
      ),
    );
  }

  Widget _periodSwitch() {
    return Container(
      padding: const EdgeInsets.all(4),
      decoration: BoxDecoration(color: Dc.input, borderRadius: BorderRadius.circular(99)),
      child: Row(children: [
        for (final p in const [('month', 'Ай сайын'), ('year', 'Жылына · 2 ай тегін')])
          Expanded(
            child: GestureDetector(
              onTap: () {
                setState(() => _period = p.$1);
                _requoteSoon();
              },
              child: AnimatedContainer(
                duration: const Duration(milliseconds: 250),
                padding: const EdgeInsets.symmetric(vertical: 9),
                decoration: BoxDecoration(
                  color: _period == p.$1 ? Dc.ink : Colors.transparent,
                  borderRadius: BorderRadius.circular(99),
                ),
                child: Text(p.$2,
                    textAlign: TextAlign.center,
                    style: TextStyle(
                        fontWeight: FontWeight.w700, fontSize: 12.5, color: _period == p.$1 ? Colors.white : Dc.muted)),
              ),
            ),
          ),
      ]),
    );
  }

  Widget _addonRow(Json a) {
    final key = a['key'] as String;
    final qty = _addons[key] ?? 0;
    final max = a['max'] as int;
    void change(int d) {
      setState(() => _addons[key] = (qty + d).clamp(0, max).toInt());
      _requoteSoon();
    }

    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 6),
      child: Row(children: [
        Expanded(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(a['name'] as String, style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 13.5)),
            Text('${tenge(a['price'] as num)} / ${a['unit']}', style: const TextStyle(fontSize: 12, color: Dc.muted)),
          ]),
        ),
        Container(
          decoration: BoxDecoration(color: Dc.input, borderRadius: BorderRadius.circular(99)),
          child: Row(children: [
            IconButton(
                tooltip: 'Азайту',
                visualDensity: VisualDensity.compact,
                onPressed: qty > 0 ? () => change(-1) : null,
                icon: const Icon(Icons.remove)),
            SizedBox(width: 20, child: Text('$qty', textAlign: TextAlign.center, style: const TextStyle(fontWeight: FontWeight.w800))),
            IconButton(
                key: Key('co-add-$key'),
                tooltip: 'Көбейту',
                visualDensity: VisualDensity.compact,
                onPressed: qty < max ? () => change(1) : null,
                icon: const Icon(Icons.add)),
          ]),
        ),
      ]),
    );
  }

  Widget _summary() {
    final q = _quote;
    Widget row(String k, String v, {Color? color, bool big = false}) => Padding(
          padding: const EdgeInsets.symmetric(vertical: 4),
          child: Row(children: [
            Expanded(
                child: Text(k,
                    style: TextStyle(color: big ? Dc.ink : Dc.muted, fontWeight: big ? FontWeight.w800 : FontWeight.w500))),
            Text(v, style: TextStyle(fontWeight: FontWeight.w800, fontSize: big ? 21 : 14, color: color ?? Dc.ink)),
          ]),
        );
    return AnimatedOpacity(
      duration: const Duration(milliseconds: 200),
      opacity: _quoting ? 0.5 : 1,
      child: Column(children: [
        const Divider(color: Dc.line),
        row('Аралық сома', q == null ? '—' : tenge(q['subtotal'] as num)),
        if (q != null && (q['discount'] as num) > 0)
          row('Жеңілдік (${q['promo']})', '−${tenge(q['discount'] as num)}', color: Dc.green2),
        row('Барлығы', q == null ? '—' : tenge(q['total'] as num), big: true),
      ]),
    );
  }

  Widget _field(TextEditingController c, String label, String hint, String errKey,
      {TextInputType? keyboard,
      List<TextInputFormatter>? formatters,
      bool obscure = false,
      FocusNode? focus,
      Widget? suffix,
      TextCapitalization caps = TextCapitalization.none}) {
    return TextField(
      key: Key('co-$errKey'),
      controller: c,
      focusNode: focus,
      keyboardType: keyboard,
      inputFormatters: formatters,
      obscureText: obscure,
      textCapitalization: caps,
      autocorrect: false,
      enableSuggestions: false,
      onChanged: (_) {
        if (_errors.containsKey(errKey)) setState(() => _errors.remove(errKey));
      },
      decoration: InputDecoration(
        labelText: label,
        hintText: hint,
        errorText: _errors[errKey],
        suffixIcon: suffix,
        suffixIconConstraints: const BoxConstraints(minWidth: 0, minHeight: 0),
      ),
    );
  }

  Widget _history() {
    final list = (_billing!['history'] as List).cast<Json>().take(4);
    return Panel(
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        const SectionTitle('Төлемдер тарихы'),
        const SizedBox(height: 6),
        for (final h in list)
          ListTile(
            contentPadding: EdgeInsets.zero,
            leading: const CircleAvatar(backgroundColor: Color(0x1F2F7D55), child: Icon(Icons.check_rounded, color: Dc.green2)),
            title: Text('${h['plan_name']} · ${tenge(h['total'] as num)}', style: const TextStyle(fontWeight: FontWeight.w700)),
            subtitle: Text('${h['receipt_no']} · ${h['card']}', style: const TextStyle(fontSize: 12)),
            trailing: Text((h['created_at'] as String).substring(0, 10), style: const TextStyle(fontSize: 11.5, color: Dc.muted)),
          ),
      ]),
    );
  }

  /// Төлеу анимациясы: фон бұлдырайды, карта ортаға шығады, сосын жасыл болып «дайын» белгісі.
  Widget _overlay() {
    final done = _phase == _Phase.done;
    final r = _receipt;
    final paidCard = (r?['card'] as String?) ?? '';
    return TweenAnimationBuilder<double>(
      tween: Tween(begin: 0, end: 1),
      duration: const Duration(milliseconds: 450),
      curve: Curves.easeOutCubic,
      builder: (context, v, child) => BackdropFilter(
        filter: ImageFilter.blur(sigmaX: 18 * v, sigmaY: 18 * v),
        child: ColoredBox(color: Dc.paper.withValues(alpha: 0.55 * v), child: Opacity(opacity: v, child: child)),
      ),
      child: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(24),
            child: Column(mainAxisSize: MainAxisSize.min, children: [
              Text(done ? 'Бәрі дайын!' : 'Төлемді қорғап жатырмыз',
                  style: const TextStyle(fontSize: 22, fontWeight: FontWeight.w900, color: Dc.ink)),
              const SizedBox(height: 18),
              TweenAnimationBuilder<double>(
                key: ValueKey(done),
                tween: Tween(begin: done ? 0.92 : 0.85, end: 1),
                duration: const Duration(milliseconds: 700),
                curve: Curves.elasticOut,
                builder: (context, s, child) => Transform.scale(scale: s, child: child),
                child: PayCard(
                  number: done ? '' : _digits,
                  last4: done ? paidCard.split(' ').last : null,
                  holder: _holder.text,
                  expiry: done ? '' : _exp.text,
                  cvvLength: 0,
                  brand: done ? paidCard.split(' ').first.toLowerCase() : _brand,
                  colors: done ? _paidSkin : _skins[_skin]!,
                  flipped: false,
                ),
              ),
              const SizedBox(height: 24),
              if (!done) ...[
                SizedBox(
                  width: 200,
                  child: ClipRRect(
                    borderRadius: BorderRadius.circular(9),
                    child: const LinearProgressIndicator(minHeight: 5, color: Dc.green2, backgroundColor: Dc.line),
                  ),
                ),
                const SizedBox(height: 12),
                const Text('Төлем өңделуде…', style: TextStyle(fontWeight: FontWeight.w800, fontSize: 16)),
                const Text('Банкпен қауіпсіз байланыс орнатылуда', style: TextStyle(color: Dc.muted)),
              ] else ...[
                TweenAnimationBuilder<double>(
                  tween: Tween(begin: 0, end: 1),
                  duration: const Duration(milliseconds: 600),
                  curve: Curves.elasticOut,
                  builder: (context, s, child) => Transform.scale(scale: s, child: child),
                  child: const CircleAvatar(
                      radius: 26, backgroundColor: Color(0xFF2F9963), child: Icon(Icons.check_rounded, color: Colors.white, size: 30)),
                ),
                const SizedBox(height: 10),
                const Text('Төлем сәтті өтті!', style: TextStyle(fontWeight: FontWeight.w900, fontSize: 17)),
                const Text('Демо режим: ақша алынған жоқ', style: TextStyle(color: Dc.muted)),
                const SizedBox(height: 16),
                if (r != null)
                  Panel(
                    padding: const EdgeInsets.all(14),
                    child: Column(children: [
                      for (final kv in [
                        ('Түбіртек', r['receipt_no']),
                        ('Сома', tenge(r['total'] as num)),
                        ('Карта', r['card']),
                        ('Тариф', '${r['plan_name']} · ${r['valid_until']} дейін'),
                      ])
                        Padding(
                          padding: const EdgeInsets.symmetric(vertical: 4),
                          child: Row(children: [
                            Expanded(child: Text(kv.$1, style: const TextStyle(color: Dc.muted))),
                            Text('${kv.$2}', style: const TextStyle(fontWeight: FontWeight.w800)),
                          ]),
                        ),
                    ]),
                  ),
                const SizedBox(height: 16),
                Row(mainAxisSize: MainAxisSize.min, children: [
                  FilledButton(
                    key: const Key('co-done'),
                    style: FilledButton.styleFrom(backgroundColor: Dc.ink, shape: const StadiumBorder()),
                    onPressed: () => Navigator.of(context).pop(true),
                    child: const Text('Дайын'),
                  ),
                  const SizedBox(width: 10),
                  OutlinedButton(
                      onPressed: _again,
                      style: OutlinedButton.styleFrom(shape: const StadiumBorder()),
                      child: const Text('Тағы төлеу')),
                ]),
              ],
            ]),
          ),
        ),
      ),
    );
  }
}

/// Банк картасының көрінісі: нөмір енгізілгенде жаңарады, CVV өрісінде аударылады.
class PayCard extends StatelessWidget {
  const PayCard({
    super.key,
    required this.number,
    required this.holder,
    required this.expiry,
    required this.cvvLength,
    required this.brand,
    required this.colors,
    required this.flipped,
    this.last4,
  });

  final String number;
  final String? last4; // нәтиже экранында: тек соңғы 4 сан
  final String holder;
  final String expiry;
  final int cvvLength;
  final String brand;
  final List<Color> colors;
  final bool flipped;

  String get shownNumber {
    if (last4 != null) return '•••• •••• •••• $last4';
    final padded = number.padRight(16, '•');
    return padded.replaceAllMapped(RegExp(r'(.{4})(?=.)'), (m) => '${m.group(1)} ');
  }

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(builder: (context, c) {
      final w = math.min(c.maxWidth, 340.0);
      final h = w / 1.586;
      return TweenAnimationBuilder<double>(
        tween: Tween(end: flipped ? math.pi : 0),
        duration: const Duration(milliseconds: 650),
        curve: Curves.easeOutBack,
        builder: (context, a, _) {
          final showBack = a > math.pi / 2;
          return Transform(
            alignment: Alignment.center,
            transform: Matrix4.identity()
              ..setEntry(3, 2, 0.0012)
              ..rotateY(a),
            child: showBack
                ? Transform(alignment: Alignment.center, transform: Matrix4.rotationY(math.pi), child: _face(w, h, back: true))
                : _face(w, h),
          );
        },
      );
    });
  }

  Widget _face(double w, double h, {bool back = false}) {
    final white = Colors.white.withValues(alpha: 0.95);
    return AnimatedContainer(
      duration: const Duration(milliseconds: 500),
      width: w,
      height: h,
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(18),
        gradient: LinearGradient(colors: colors, begin: Alignment.topLeft, end: Alignment.bottomRight, stops: const [0, 0.45, 1]),
        boxShadow: [BoxShadow(color: colors[1].withValues(alpha: 0.5), blurRadius: 30, offset: const Offset(0, 16))],
      ),
      child: back
          ? Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              SizedBox(height: h * 0.12),
              Container(height: h * 0.2, color: const Color(0xFF0E1512)),
              Padding(
                padding: EdgeInsets.fromLTRB(w * 0.06, h * 0.08, w * 0.06, 0),
                child: Row(children: [
                  Expanded(
                      child: Container(
                          height: h * 0.16,
                          decoration: BoxDecoration(color: const Color(0xFFF4F1EA), borderRadius: BorderRadius.circular(4)))),
                  const SizedBox(width: 8),
                  Container(
                    padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
                    decoration: BoxDecoration(color: Colors.white, borderRadius: BorderRadius.circular(6)),
                    child: Text(cvvLength == 0 ? '•••' : '•' * cvvLength,
                        style: const TextStyle(fontWeight: FontWeight.w800, letterSpacing: 2, color: Dc.ink)),
                  ),
                ]),
              ),
              const Spacer(),
              Padding(
                padding: EdgeInsets.all(w * 0.06),
                child: Text('DalaCarbon AI · демо карта. Ақша алынбайды.', style: TextStyle(color: white, fontSize: 10)),
              ),
            ])
          : Padding(
              padding: EdgeInsets.all(w * 0.06),
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Row(children: [
                  Container(
                    width: 38,
                    height: 28,
                    decoration: BoxDecoration(
                      borderRadius: BorderRadius.circular(6),
                      gradient: const LinearGradient(colors: [Color(0xFFF7E1A1), Color(0xFFC9A24C), Color(0xFFF2D68A)]),
                    ),
                  ),
                  const SizedBox(width: 8),
                  Icon(Icons.wifi_rounded, color: white, size: 18),
                  const Spacer(),
                  _BrandMark(brand: brand),
                ]),
                const Spacer(),
                FittedBox(
                  fit: BoxFit.scaleDown,
                  child: Text(shownNumber,
                      style: TextStyle(
                          color: white,
                          fontSize: 21,
                          fontWeight: FontWeight.w600,
                          letterSpacing: 2.2,
                          fontFeatures: const [FontFeature.tabularFigures()])),
                ),
                SizedBox(height: h * 0.08),
                Row(crossAxisAlignment: CrossAxisAlignment.end, children: [
                  Expanded(
                    child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                      Text('КАРТА ИЕСІ', style: TextStyle(color: white.withValues(alpha: 0.7), fontSize: 9, letterSpacing: 1)),
                      Text(holder.trim().isEmpty ? 'АТЫ-ЖӨНІ' : holder.trim().toUpperCase(),
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(color: white, fontWeight: FontWeight.w700, fontSize: 13, letterSpacing: 0.8)),
                    ]),
                  ),
                  Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Text('МЕРЗІМІ', style: TextStyle(color: white.withValues(alpha: 0.7), fontSize: 9, letterSpacing: 1)),
                    Text(expiry.isEmpty ? 'АА/ЖЖ' : expiry, style: TextStyle(color: white, fontWeight: FontWeight.w700, fontSize: 13)),
                  ]),
                ]),
              ]),
            ),
    );
  }
}

class _BrandMark extends StatelessWidget {
  const _BrandMark({required this.brand});

  final String brand;

  @override
  Widget build(BuildContext context) {
    if (brand == 'mastercard') {
      return SizedBox(
        width: 42,
        height: 26,
        child: Stack(children: [
          const Positioned(left: 0, child: CircleAvatar(radius: 13, backgroundColor: Color(0xFFEB001B))),
          Positioned(left: 16, child: CircleAvatar(radius: 13, backgroundColor: const Color(0xFFF79E1B).withValues(alpha: 0.92))),
        ]),
      );
    }
    final label = cardBrandLabel[brand];
    if (label == null) return const SizedBox(height: 26);
    return Text(label,
        style: TextStyle(
            color: Colors.white,
            fontSize: brand == 'visa' ? 21 : 14,
            fontWeight: FontWeight.w900,
            fontStyle: brand == 'visa' ? FontStyle.italic : FontStyle.normal));
  }
}

/// «4242424242424242» → «4242 4242 4242 4242» (ең көбі 19 сан).
class _CardNumberFormatter extends TextInputFormatter {
  @override
  TextEditingValue formatEditUpdate(TextEditingValue oldValue, TextEditingValue newValue) {
    final d = onlyDigits(newValue.text);
    final text = groupCard(d.length > 19 ? d.substring(0, 19) : d);
    return TextEditingValue(text: text, selection: TextSelection.collapsed(offset: text.length));
  }
}

/// «0429» → «04/29»
class _ExpiryFormatter extends TextInputFormatter {
  @override
  TextEditingValue formatEditUpdate(TextEditingValue oldValue, TextEditingValue newValue) {
    var d = onlyDigits(newValue.text);
    if (d.length > 4) d = d.substring(0, 4);
    if (d.length == 1 && int.parse(d) > 1) d = '0$d';
    final deleting = newValue.text.length < oldValue.text.length;
    final text = d.length > 2 || (d.length == 2 && !deleting) ? '${d.substring(0, 2)}/${d.substring(2)}' : d;
    return TextEditingValue(text: text, selection: TextSelection.collapsed(offset: text.length));
  }
}
