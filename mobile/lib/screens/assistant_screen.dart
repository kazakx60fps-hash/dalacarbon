// ИИ көмекші: сайттағы чатпен бірдей. Сервер (Gemini агенті) пайдаланушының өз деректерін құралдармен оқиды.
import 'package:flutter/material.dart';

import '../api/api.dart';
import '../state/app_state.dart';
import '../theme.dart';

const _suggestions = [
  'Алқаптарым жылына қанша табыс әкеледі?',
  '300 га алқапқа көміртегі есебін шығар',
  'Бүгін қандай жұмыстар бар?',
  'Топырақтағы көміртегін қалай арттырамын?',
];

const _toolLabels = {
  'get_overview': 'Шолу',
  'list_parcels': 'Алқаптар',
  'estimate_carbon': 'Есептеу',
  'get_monthly_sequestration': 'Талдау',
  'get_schedule': 'Кесте',
  'get_messages': 'Хабарлар',
  'get_ndvi_map_info': 'NDVI картасы',
};

class AssistantScreen extends StatefulWidget {
  const AssistantScreen({super.key});

  @override
  State<AssistantScreen> createState() => _AssistantScreenState();
}

class _AssistantScreenState extends State<AssistantScreen> {
  final _input = TextEditingController();
  final _scroll = ScrollController();
  final _focus = FocusNode();
  bool _busy = false;
  String? _error;
  String? _failed; // қате шыққан сұрақ — «Қайталау» үшін

  List<Json> get _chat => AppState.i.chat;

  @override
  void initState() {
    super.initState();
    _input.addListener(() => setState(() {}));
    _focus.addListener(() => setState(() {}));
    WidgetsBinding.instance.addPostFrameCallback((_) => _toBottom(jump: true));
  }

  @override
  void dispose() {
    _input.dispose();
    _scroll.dispose();
    _focus.dispose();
    super.dispose();
  }

  void _toBottom({bool jump = false}) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!_scroll.hasClients) return;
      final end = _scroll.position.maxScrollExtent;
      jump ? _scroll.jumpTo(end) : _scroll.animateTo(end, duration: const Duration(milliseconds: 350), curve: Curves.easeOutCubic);
    });
  }

  Future<void> _ask(String raw) async {
    final text = raw.trim();
    if (text.isEmpty || _busy) return;
    setState(() {
      _busy = true;
      _error = null;
      _failed = null;
      _chat.add({'role': 'user', 'text': text});
      _input.clear();
    });
    _toBottom();
    try {
      final history = _chat.map((m) => {'role': m['role'], 'text': m['text']}).toList();
      final res = await Api.instance.assistant(history);
      _chat.add({'role': 'assistant', 'text': res['reply'] as String? ?? '', 'tools': res['tools'] ?? const []});
    } on ApiException catch (e) {
      _chat.removeLast(); // жауапсыз сұрақ тарихта қалмайды
      _error = e.message;
      _failed = text;
    }
    if (!mounted) return;
    setState(() => _busy = false);
    _toBottom();
  }

  void _reset() {
    if (_busy) return;
    setState(() {
      _chat.clear();
      _error = null;
      _failed = null;
    });
  }

  @override
  Widget build(BuildContext context) {
    final name = (AppState.i.user?['display_name'] as String?) ?? '';
    final items = <Widget>[
      _Bubble.bot(text: 'Сәлеметсіз бе${name.isEmpty ? '' : ', $name'}! Мен алқаптарыңыз, көміртегі есебі, '
          'кесте мен NDVI картасы туралы сұрақтарға жауап беремін.'),
      for (final m in _chat)
        m['role'] == 'user'
            ? _Bubble.user(text: m['text'] as String)
            : _Bubble.bot(text: m['text'] as String, tools: ((m['tools'] as List?) ?? const []).cast<String>()),
      if (_failed != null) _Bubble.user(text: _failed!, faded: true),
      if (_busy) const _Typing(),
      if (_error != null) _ErrorBubble(message: _error!, onRetry: () => _ask(_failed ?? '')),
    ];

    return Scaffold(
      backgroundColor: Dc.paper,
      appBar: AppBar(
        backgroundColor: Dc.paper,
        surfaceTintColor: Colors.transparent,
        titleSpacing: 0,
        title: Row(children: [
          const _Avatar(size: 38),
          const SizedBox(width: 10),
          Expanded(
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              const Text('Дала көмекшісі', style: TextStyle(fontSize: 16.5, fontWeight: FontWeight.w800, color: Dc.ink)),
              Row(children: [
                Container(width: 7, height: 7, decoration: const BoxDecoration(color: Dc.leaf, shape: BoxShape.circle)),
                const SizedBox(width: 5),
                const Flexible(
                  child: Text('Алқаптарыңыздың деректерімен',
                      overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: 12, color: Dc.muted)),
                ),
              ]),
            ]),
          ),
        ]),
        actions: [
          IconButton(tooltip: 'Жаңа әңгіме', onPressed: _busy ? null : _reset, icon: const Icon(Icons.refresh_rounded)),
        ],
      ),
      body: Column(children: [
        Expanded(
          child: ListView.separated(
            controller: _scroll,
            padding: const EdgeInsets.fromLTRB(14, 8, 14, 12),
            itemCount: items.length,
            separatorBuilder: (_, __) => const SizedBox(height: 10),
            itemBuilder: (_, i) => items[i],
          ),
        ),
        if (_chat.isEmpty && !_busy)
          SizedBox(
            height: 44,
            child: ListView.separated(
              scrollDirection: Axis.horizontal,
              padding: const EdgeInsets.symmetric(horizontal: 14),
              itemCount: _suggestions.length,
              separatorBuilder: (_, __) => const SizedBox(width: 8),
              itemBuilder: (_, i) => ActionChip(
                label: Text(_suggestions[i]),
                labelStyle: const TextStyle(color: Dc.green, fontWeight: FontWeight.w600, fontSize: 12.5),
                backgroundColor: Colors.white,
                side: BorderSide(color: Dc.green.withValues(alpha: 0.25)),
                shape: const StadiumBorder(),
                onPressed: () => _ask(_suggestions[i]),
              ),
            ),
          ),
        SafeArea(
          top: false,
          child: Padding(
            padding: const EdgeInsets.fromLTRB(12, 8, 12, 6),
            child: Column(mainAxisSize: MainAxisSize.min, children: [
              Container(
                padding: const EdgeInsets.fromLTRB(16, 4, 5, 4),
                decoration: BoxDecoration(
                  color: Colors.white,
                  borderRadius: BorderRadius.circular(22),
                  border: Border.all(color: _focus.hasFocus ? Dc.green.withValues(alpha: 0.4) : Dc.line),
                ),
                child: Row(crossAxisAlignment: CrossAxisAlignment.end, children: [
                  Expanded(
                    child: TextField(
                      key: const Key('ai-input'),
                      controller: _input,
                      focusNode: _focus,
                      minLines: 1,
                      maxLines: 5,
                      maxLength: 2000,
                      textInputAction: TextInputAction.send,
                      onSubmitted: _ask,
                      decoration: const InputDecoration(
                        hintText: 'Сұрағыңызды жазыңыз…',
                        filled: false,
                        counterText: '',
                        border: InputBorder.none,
                        enabledBorder: InputBorder.none,
                        focusedBorder: InputBorder.none,
                        contentPadding: EdgeInsets.symmetric(vertical: 12),
                      ),
                    ),
                  ),
                  const SizedBox(width: 6),
                  AnimatedScale(
                    scale: _input.text.trim().isEmpty || _busy ? 0.9 : 1,
                    duration: const Duration(milliseconds: 220),
                    child: IconButton.filled(
                      key: const Key('ai-send'),
                      tooltip: 'Жіберу',
                      style: IconButton.styleFrom(
                        backgroundColor: Dc.green,
                        disabledBackgroundColor: Dc.green.withValues(alpha: 0.3),
                        fixedSize: const Size(44, 44),
                        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(15)),
                      ),
                      onPressed: _input.text.trim().isEmpty || _busy ? null : () => _ask(_input.text),
                      icon: const Icon(Icons.arrow_upward_rounded, color: Colors.white),
                    ),
                  ),
                ]),
              ),
              const SizedBox(height: 6),
              const Text('Сұрақтар Google Gemini-ге жіберіледі. Маңызды шешім алдында жауапты тексеріңіз.',
                  textAlign: TextAlign.center, style: TextStyle(fontSize: 10.5, color: Dc.muted)),
            ]),
          ),
        ),
      ]),
    );
  }
}

class _Avatar extends StatelessWidget {
  const _Avatar({required this.size});

  final double size;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: size,
      height: size,
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(size * 0.32),
        gradient: const LinearGradient(colors: [Dc.green2, Dc.green], begin: Alignment.topLeft, end: Alignment.bottomRight),
        boxShadow: [BoxShadow(color: Dc.green.withValues(alpha: 0.35), blurRadius: 12, offset: const Offset(0, 5))],
      ),
      child: Icon(Icons.auto_awesome_rounded, color: Dc.goldHi, size: size * 0.5),
    );
  }
}

/// Хабар көпіршігі: шығу анимациясымен (төменнен жоғары, мөлдірліктен).
class _Bubble extends StatelessWidget {
  const _Bubble.user({required this.text, this.faded = false})
      : mine = true,
        tools = const [];
  const _Bubble.bot({required this.text, this.tools = const []})
      : mine = false,
        faded = false;

  final String text;
  final bool mine;
  final bool faded;
  final List<String> tools;

  @override
  Widget build(BuildContext context) {
    final labels = tools.map((t) => _toolLabels[t]).whereType<String>().toSet().toList();
    final bubble = Container(
      constraints: BoxConstraints(maxWidth: MediaQuery.sizeOf(context).width * 0.82),
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
      decoration: BoxDecoration(
        color: mine ? Dc.green : Colors.white,
        border: mine ? null : Border.all(color: Dc.line),
        borderRadius: BorderRadius.only(
          topLeft: const Radius.circular(18),
          topRight: const Radius.circular(18),
          bottomLeft: Radius.circular(mine ? 18 : 6),
          bottomRight: Radius.circular(mine ? 6 : 18),
        ),
      ),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
        if (mine)
          Text(text, style: const TextStyle(color: Colors.white, fontSize: 14.5, height: 1.4))
        else
          MiniMarkdown(text),
        if (labels.isNotEmpty) ...[
          const SizedBox(height: 8),
          Wrap(spacing: 5, runSpacing: 5, children: [
            for (final l in labels)
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
                decoration: BoxDecoration(color: Dc.leaf.withValues(alpha: 0.16), borderRadius: BorderRadius.circular(99)),
                child: Text(l, style: const TextStyle(fontSize: 11, color: Dc.green2, fontWeight: FontWeight.w600)),
              ),
          ]),
        ],
      ]),
    );
    return TweenAnimationBuilder<double>(
      tween: Tween(begin: 0, end: 1),
      duration: const Duration(milliseconds: 420),
      curve: Curves.easeOutBack,
      builder: (context, v, child) => Opacity(
        opacity: v.clamp(0, 1).toDouble() * (faded ? 0.55 : 1),
        child: Transform.translate(offset: Offset(0, 12 * (1 - v)), child: child),
      ),
      child: Align(alignment: mine ? Alignment.centerRight : Alignment.centerLeft, child: bubble),
    );
  }
}

/// Модель жауабындағы қарапайым белгілеу: **қалың**, «- » тізім, «1. » нөмірлі тізім.
class MiniMarkdown extends StatelessWidget {
  const MiniMarkdown(this.text, {super.key});

  final String text;

  static const _base = TextStyle(color: Dc.ink, fontSize: 14.5, height: 1.45);

  static List<TextSpan> spans(String line) {
    final out = <TextSpan>[];
    final re = RegExp(r'\*\*([^*]+)\*\*');
    var i = 0;
    for (final m in re.allMatches(line)) {
      if (m.start > i) out.add(TextSpan(text: line.substring(i, m.start)));
      out.add(TextSpan(text: m.group(1), style: const TextStyle(fontWeight: FontWeight.w800)));
      i = m.end;
    }
    if (i < line.length) out.add(TextSpan(text: line.substring(i).replaceAll('**', '')));
    return out;
  }

  @override
  Widget build(BuildContext context) {
    final rows = <Widget>[];
    for (final raw in text.replaceAll('\r', '').split('\n')) {
      final line = raw.trim();
      if (line.isEmpty) continue;
      final bullet = RegExp(r'^[-*•]\s+(.*)$').firstMatch(line);
      final num = RegExp(r'^(\d+)[.)]\s+(.*)$').firstMatch(line);
      if (rows.isNotEmpty) rows.add(SizedBox(height: bullet != null || num != null ? 3 : 7));
      if (bullet != null || num != null) {
        rows.add(Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          SizedBox(
            width: 18,
            child: Text(bullet != null ? '•' : '${num!.group(1)}.',
                style: _base.copyWith(color: Dc.green2, fontWeight: FontWeight.w800)),
          ),
          Expanded(child: Text.rich(TextSpan(style: _base, children: spans(bullet?.group(1) ?? num!.group(2)!)))),
        ]));
      } else {
        rows.add(Text.rich(TextSpan(style: _base, children: spans(line.replaceFirst(RegExp(r'^#+\s*'), '')))));
      }
    }
    return Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: rows);
  }
}

class _Typing extends StatefulWidget {
  const _Typing();

  @override
  State<_Typing> createState() => _TypingState();
}

class _TypingState extends State<_Typing> with SingleTickerProviderStateMixin {
  late final AnimationController _c = AnimationController(vsync: this, duration: const Duration(milliseconds: 1100))..repeat();

  @override
  void dispose() {
    _c.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Align(
      alignment: Alignment.centerLeft,
      child: Semantics(
        label: 'Көмекші жазып жатыр',
        child: Container(
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 15),
          decoration: BoxDecoration(
            color: Colors.white,
            border: Border.all(color: Dc.line),
            borderRadius: const BorderRadius.only(
                topLeft: Radius.circular(18), topRight: Radius.circular(18), bottomRight: Radius.circular(18), bottomLeft: Radius.circular(6)),
          ),
          child: AnimatedBuilder(
            animation: _c,
            builder: (context, _) => Row(mainAxisSize: MainAxisSize.min, children: [
              for (var i = 0; i < 3; i++) ...[
                if (i > 0) const SizedBox(width: 5),
                Builder(builder: (_) {
                  final t = ((_c.value - i * 0.14) % 1.0);
                  final up = t < 0.4 ? (t < 0.2 ? t / 0.2 : (0.4 - t) / 0.2) : 0.0;
                  return Transform.translate(
                    offset: Offset(0, -5 * up),
                    child: Container(
                      width: 7,
                      height: 7,
                      decoration: BoxDecoration(color: Dc.green2.withValues(alpha: 0.35 + 0.65 * up), shape: BoxShape.circle),
                    ),
                  );
                }),
              ],
            ]),
          ),
        ),
      ),
    );
  }
}

class _ErrorBubble extends StatelessWidget {
  const _ErrorBubble({required this.message, required this.onRetry});

  final String message;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) {
    return Align(
      alignment: Alignment.centerLeft,
      child: Container(
        constraints: BoxConstraints(maxWidth: MediaQuery.sizeOf(context).width * 0.82),
        padding: const EdgeInsets.fromLTRB(14, 10, 6, 6),
        decoration: BoxDecoration(
          color: const Color(0xFFFDF0EE),
          border: Border.all(color: Dc.danger.withValues(alpha: 0.25)),
          borderRadius: BorderRadius.circular(16),
        ),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(message, style: const TextStyle(color: Dc.danger, height: 1.4)),
          TextButton.icon(
            onPressed: onRetry,
            style: TextButton.styleFrom(foregroundColor: Dc.danger, padding: const EdgeInsets.symmetric(horizontal: 8)),
            icon: const Icon(Icons.refresh_rounded, size: 18),
            label: const Text('Қайталау', style: TextStyle(fontWeight: FontWeight.w700)),
          ),
        ]),
      ),
    );
  }
}

/// Басты беттердегі «ИИ көмекші» батырмасы: жұмсақ «тыныс алу» жарқылымен.
class AssistantFab extends StatefulWidget {
  const AssistantFab({super.key, required this.onPressed});

  final VoidCallback onPressed;

  @override
  State<AssistantFab> createState() => _AssistantFabState();
}

class _AssistantFabState extends State<AssistantFab> with SingleTickerProviderStateMixin {
  late final AnimationController _c = AnimationController(vsync: this, duration: const Duration(milliseconds: 2400))..repeat();

  @override
  void dispose() {
    _c.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: _c,
      builder: (context, child) {
        final t = _c.value;
        return DecoratedBox(
          decoration: BoxDecoration(
            borderRadius: BorderRadius.circular(30),
            boxShadow: [
              BoxShadow(color: Dc.green.withValues(alpha: 0.45 * (1 - t)), blurRadius: 4 + 18 * t, spreadRadius: 10 * t),
            ],
          ),
          child: child,
        );
      },
      child: FloatingActionButton.extended(
        heroTag: 'ai-fab',
        onPressed: widget.onPressed,
        backgroundColor: Dc.green,
        foregroundColor: Colors.white,
        elevation: 6,
        icon: const Icon(Icons.auto_awesome_rounded, color: Dc.goldHi),
        label: const Text('ИИ көмекші', style: TextStyle(fontWeight: FontWeight.w700)),
      ),
    );
  }
}
