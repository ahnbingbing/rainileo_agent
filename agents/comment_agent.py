"""Comment agent (PD 2026-11-12) — reply to the UN-REPLIED viewer comments on our own
videos (the backlog PD can't keep up with). Batch, not real-time. See
notes/comment_agent_spec.md.

SAFETY: posts NOTHING unless explicitly flagged. Default run = DRY (fetch + draft + print).
- `COMMENT_AGENT_POST=1`  → actually post.
- `COMMENT_AGENT_AUTOPOST_SAFE=1` → auto-post the auto lanes; without it everything queues for PD.
Three lanes (see classify): SAFE → warm LLM reply; AMBIGUOUS → emoji-only reply (PD 2026-12-05:
"애매한건 그냥 이모지로 답해" — the unclear-but-not-risky residual gets a harmless emoji instead of
waiting on PD); APPROVAL → PD must see it, nothing auto-posts. The risky gates (negative / question /
sensitive) always force APPROVAL, so a complaint/question/health-money comment never gets an auto
reply of any kind. Anti-fabrication: LLM replies are grounded in CHARACTER_FACTS + the video; unknown
→ emoji, never a guess (mirrors the caption discipline). OpenAI-primary cascade (PD: no Anthropic for
small text gen).
"""
from __future__ import annotations

import json
import logging
import os
import re

log = logging.getLogger("agents.comment_agent")

# ── classification ──────────────────────────────────────────────────────────
# SAFE = a SHORT, clearly-positive comment (praise / affection / emoji / laughter) → a warm
# thanks can't go wrong. Everything with any risk of a wrong reply stays PD approval: questions
# (could hallucinate a pet fact), anything sensitive (health/death/money/real people), anything
# negative (a complaint must never get a cheery auto-reply), long/ambiguous. PD 2026-11-23: widen
# SAFE beyond emoji-only — simple praise like "Super", "best", "멋져요", "👏" is fine to auto-answer;
# the win is engagement, and these carry no factual/tone risk. Still err to approval when unsure.
#
# PD 2026-12-04: the audience is SEA-majority (Indonesia ~50%) + global-south, so most praise
# arrived in Indonesian/Vietnamese/Spanish/… — the KO/EN-only vocab routed nearly all of it to the
# approval queue, i.e. it "wasn't auto-replying". Widen the positive vocab to the audience's real
# languages. The reply itself already speaks the commenter's language (see _SYS), so only this gate
# was the bottleneck.
#   ★ SAFETY INVARIANT (do not break): a complaint must NEVER get a cheery auto-reply. _NEGATIVE /
#   _QUESTION / _SENSITIVE are checked BEFORE _AFFECTION and short-circuit to approval. So for EVERY
#   language whose positive words you add below, you MUST also add that language's negation/question/
#   sensitive markers — otherwise "tidak lucu" (not cute) / "không đẹp" (not pretty) would match a
#   positive word and auto-post. Added languages are kept in lockstep across all four regexes. Latin
#   short words use \b to avoid substring false-matches (e.g. 'suka' in 'sukar'); CJK has no spaces
#   so no \b. When unsure about a language, leave it out — the default is approval, which is safe.
_AFFECTION = re.compile(
    # ── Korean ──
    r"(귀여|이뻐|예뻐|이쁘|예쁘|사랑|최고|좋아|좋다|좋네|좋은|잘.?생|천사|복슬|말랑|보들|깜찍|멋지|멋있|"
    r"짱|대박|심쿵|힐링|행복|소중|웃기|넘나|넘.?귀|너무.?좋|응원|축복|건강|오래.?살|"
    # ── emoji / symbols ──
    r"♥|❤|💕|💖|💗|😍|🥰|😻|😺|🐾|👍|💯|🔥|👏|😂|🤣|✨|🥹|😊|"
    # ── English ──
    r"cute|adorable|love( it| them)?|lovely|precious|sweet|super|best|awesome|amazing|wonderful|"
    r"nice|good|great|cool|wow+|perfect|beautiful|pretty|happy|haha+|hehe+|lol|lmao|"
    # ── Indonesian / Malay (audience #1, ~50%) ──
    r"lucu|imut|gemas|gemes|menggemas|cantik|ganteng|\bbagus\b|keren|hebat|\bmanis\b|mantap|\bindah\b|"
    r"\bsuka\b|cinta|sayang|sehat|\bsalam\b|pinter|pintar|\bbaik\b|semoga|"
    # ── Vietnamese ──
    r"dễ thương|đáng yêu|\bxinh\b|\bcưng\b|\byêu\b|\bthích\b|tuyệt|\bđẹp\b|\bgiỏi\b|\bkhỏe\b|"
    # ── Spanish ──
    r"lind[oa]|hermos[oa]|precios[oa]|bonit[oa]|\bamor\b|\bbell[oa]\b|guap[oa]|encant|"
    # ── Portuguese ──
    r"fof[oa]|fofinh[oa]|\bamo\b|maravilh|ador(o|ável|avel)|"
    # ── Japanese ──
    r"かわいい|可愛|かわ|癒|大好|素敵|最高|"
    # ── Thai / Tagalog / Turkish / Arabic / Russian (high-confidence words only) ──
    r"น่ารัก|สวย|เก่ง|gwapo|maganda|ang cute|ang ganda|\bkyut\b|tatlı|sevimli|güzel|harika|"
    r"جميل|رائع|حلو|мил|прелест|красив|люблю)",
    re.I)
_QUESTION = re.compile(
    r"[?？]|어떻|언제|어디|왜|뭐|무슨|몇|나요\b|까요\b|how |what |why |where |when |is it|does |"
    # Indonesian / Vietnamese / Spanish-Portuguese / Japanese interrogatives
    r"kenapa|mengapa|apakah|bagaimana|gimana|berapa|kapan|dimana|di mana|\bkah\b|"
    r"tại sao|thế nào|bao nhiêu|ở đâu|khi nào|\bgì\b|"
    r"por qu|porque|cómo|cuándo|dónde|cuánto|o que|\bcomo\b|quando|\bonde\b|quanto|"
    r"ですか|なぜ|どこ|いつ",
    re.I)
_SENSITIVE = re.compile(
    # Korean — stems AND common conjugations (emoji is now the default for the residual, so a
    # health/injury comment the regex misses would leak to an emoji; close the obvious holes).
    r"(아[프파픈팠퍼]|다[쳐친쳤]|수술|병원|아\s?파|죽|무지개|슬[프퍼픈펐]|사료|가격|분양|사고|싸움|학대|"
    r"엄마|아빠|함미|하비|주인|"
    # health / death / money / adoption in the audience's languages
    r"\bsakit\b|\bmati\b|meninggal|\bharga\b|\bbeli\b|\bjual\b|adopsi|"
    r"bệnh|\bốm\b|chết|\bgiá\b|\bmua\b|"
    r"muert|\bmort|enferm|doente|precio|preço|comprar|adopt|ado(c|ç)ão|"
    r"病気|値段|\bsick\b|\bdied?\b|\bdeath\b|\bprice\b|rainbow bridge)",
    re.I)
# A short comment can be negative without tripping _SENSITIVE ("별로", "안 귀여워"). A complaint must
# NEVER get an auto cheery reply → route any negation/criticism to approval before the SAFE check.
# Paired with every language added to _AFFECTION above (see SAFETY INVARIANT).
_NEGATIVE = re.compile(
    # Korean / English
    r"(별로|실망|노잼|재미없|싫|그닥|최악|아쉽|안\s?좋|안\s?귀|안\s?예|"
    r"not |n['’]?t\b|hate|worst|boring|\bbad\b|ugly|dislike|terrible|awful|"
    # Indonesian / Malay negation + "ugly/bad"
    r"\btidak\b|\btak\b|\bnggak?\b|\bngga\b|\benggak\b|\bgak\b|\bga\b|bukan|kurang|jangan|jelek|buruk|"
    # Vietnamese
    r"không|chẳng|đừng|\bxấu\b|\btệ\b|\bdở\b|"
    # Spanish / Portuguese
    r"\bno\b|\bnão\b|\bnao\b|\bfei?o\b|horr(ible|ível|ivel|oroso)|\bruim\b|\bmal[oa]\b|péssim|pessim|"
    r"\bodio\b|odeio|odiar|"
    # Thai / Japanese / Turkish / Russian / Arabic
    r"ไม่|嫌い|きらい|かわいくない|değil|kötü|çirkin|\bне\b|ужасн|سيء|قبيح|مش)",
    re.I)


def classify(text: str) -> str:
    """Route a comment into three lanes:
      'safe'      → auto-post a warm LLM reply (clear, SHORT praise — can't go wrong).
      'ambiguous' → auto-post an EMOJI-ONLY reply. PD 2026-12-05: the unclear-but-not-risky
                    residual (neutral chatter, long praise, a comment we can't read with
                    confidence) no longer waits on PD — a warm emoji carries no factual/tone
                    risk, so just acknowledge it. draft_reply() renders this deterministically.
      'approval'  → PD must see it (NOTHING auto-posts, not even an emoji).
    ★ The risky gates (negative / sensitive / question) ALWAYS win and force 'approval' — a
    complaint, a question, or anything about health/death/money must never get an auto reply of
    ANY kind, emoji included. So the only thing 'ambiguous' widens is the harmless middle."""
    t = (text or "").strip()
    if not t:
        return "approval"
    if _QUESTION.search(t) or _SENSITIVE.search(t) or _NEGATIVE.search(t):
        return "approval"
    if re.fullmatch(r"[\W\sㅋㅎㅠㅜ]+", t):
        return "safe"                               # emoji/symbol-only → emoji reply
    if _AFFECTION.search(t) and len(t) <= 40:
        return "safe"                               # clear, short praise → warm LLM reply
    return "ambiguous"                              # non-risky but unclear → emoji reply


# ── idempotency state (PD 2026-11-23 — cron wiring) ───────────────────────────
# Every comment we ACT ON is recorded here so (a) we never post the same reply twice even if a
# fresh post hasn't propagated into the YouTube reply list yet, and (b) the approval queue surfaces
# each PD-needing comment to Slack exactly ONCE, not re-spammed every cron run.
def _ensure_handled(con) -> None:
    con.execute(
        "CREATE TABLE IF NOT EXISTS handled_comments ("
        "  comment_id TEXT PRIMARY KEY,"
        "  video_id   TEXT,"
        "  action     TEXT,"          # 'posted' (we replied) | 'queued' (sent to PD for approval)
        "  handled_at TEXT)")
    con.commit()


def _seen(con, comment_id: str) -> str | None:
    r = con.execute("SELECT action FROM handled_comments WHERE comment_id=?", (comment_id,)).fetchone()
    return r[0] if r else None


def _mark(con, comment_id: str, video_id: str, action: str) -> None:
    con.execute(
        "INSERT OR REPLACE INTO handled_comments(comment_id, video_id, action, handled_at) "
        "VALUES (?,?,?, strftime('%Y-%m-%dT%H:%M:%SZ','now'))", (comment_id, video_id, action))
    con.commit()


# ── fetch ───────────────────────────────────────────────────────────────────
def _channel_id(yt) -> str:
    return yt.channels().list(part="id", mine=True).execute()["items"][0]["id"]


def _recent_videos(con, n: int) -> list[str]:
    # PUBLIC videos only — a future-scheduled upload (uploaded=1, publish_at in the future) is
    # still private and has zero viewer comments, so it just wastes the per-video fetch.
    try:
        return [r[0] for r in con.execute(
            "SELECT youtube_video_id FROM cards WHERE youtube_video_id IS NOT NULL AND uploaded=1 "
            "AND (youtube_publish_at IS NULL OR youtube_publish_at <= strftime('%Y-%m-%dT%H:%M:%SZ','now')) "
            "ORDER BY youtube_publish_at DESC LIMIT ?", (n,)).fetchall() if r[0]]
    except Exception:
        return []


def _recent_public_videos(yt, n: int) -> list[tuple]:
    """PUBLIC videos straight from the channel's uploads playlist — NOT from cards.
    PD 2026-11-12: the card-based source was blind to orphan/uncarded uploads, so their viewer
    comments were never seen (the same orphan-blindness as the RF dedup bug). Walk the uploads
    playlist (ground truth) and keep the public ones. Returns [(video_id, title), ...].
    PD 2026-12-01: `n <= 0` means ALL public videos. The old 30-video cap silently dropped every
    un-replied comment on an OLDER upload (viewers comment on back-catalog/popular videos, not just
    the newest) — the whole reason the agent looked broken. One commentThreads call per video is
    cheap (~1 quota unit), so scan the full catalog; `n > 0` still truncates for a quick local run."""
    walk_all = n <= 0
    ch = yt.channels().list(part="contentDetails", mine=True).execute()
    up = ch["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
    ids: list[str] = []
    tok = None
    while walk_all or len(ids) < max(n, 50):
        r = yt.playlistItems().list(part="contentDetails", playlistId=up,
                                    maxResults=50, pageToken=tok).execute()
        ids += [i["contentDetails"]["videoId"] for i in r.get("items", [])]
        tok = r.get("nextPageToken")
        if not tok:
            break
    out: list[tuple] = []
    for i in range(0, len(ids), 50):
        v = yt.videos().list(part="status,snippet", id=",".join(ids[i:i + 50])).execute()
        for it in v.get("items", []):
            if it["status"].get("privacyStatus") == "public":
                out.append((it["id"], it["snippet"]["title"]))
    return out if walk_all else out[:n]


def fetch_unreplied(con, yt, max_videos: int = 0, per_page: int = 100) -> list[dict]:
    """Top-level comments on PUBLIC uploads with NO reply from our channel = PD's backlog.
    `max_videos <= 0` scans the whole public catalog (default). Comments are PAGINATED per video —
    the old single-page fetch (maxResults=50, no nextPageToken) silently dropped un-replied comments
    beyond the 50 newest on any busy video (PD 2026-12-01)."""
    me = _channel_id(yt)
    out: list[dict] = []
    # Dedup by comment_id. order="time" paginates over a LIVE list — a comment arriving mid-walk
    # shifts the window, so the same top-level comment can surface on two pages. Without this set it
    # lands in the backlog twice and (since the whole backlog is fetched BEFORE any reply is posted)
    # gets replied to twice in one run — the handled_comments idempotency only guards ACROSS runs,
    # not within a single picked list. (PD 2026-12-05: a comment got two 🥰🥰 replies this way.)
    seen_ids: set[str] = set()
    for vid, title in _recent_public_videos(yt, max_videos):
        tok = None
        while True:
            try:
                resp = yt.commentThreads().list(
                    part="snippet,replies", videoId=vid, maxResults=per_page,
                    order="time", textFormat="plainText", pageToken=tok).execute()
            except Exception as e:  # noqa: BLE001
                log.info("comments for %s skipped: %s", vid, e)
                break
            for it in resp.get("items", []):
                sn = it["snippet"]
                top = sn["topLevelComment"]
                cid = top["id"]
                if cid in seen_ids:
                    continue
                # already answered by us? (check returned replies for our channel id). If the thread
                # has MORE replies than returned, be conservative and treat as answered.
                replies = (it.get("replies") or {}).get("comments", [])
                total = int(sn.get("totalReplyCount", 0) or 0)
                ours = any((r["snippet"].get("authorChannelId") or {}).get("value") == me for r in replies)
                if ours or total > len(replies):
                    continue
                s = top["snippet"]
                txt = (s.get("textDisplay") or "").strip()
                if not txt:
                    continue
                seen_ids.add(cid)
                out.append({"comment_id": cid, "video_id": vid, "video_title": title,
                            "author": s.get("authorDisplayName", ""), "text": txt[:300],
                            "likes": int(s.get("likeCount", 0) or 0), "category": classify(txt)})
            tok = resp.get("nextPageToken")
            if not tok:
                break
    return out


# ── draft ───────────────────────────────────────────────────────────────────
_SYS = (
    "너는 유튜브 채널 @ryani_n_leo의 운영자(함미하비)로서 시청자 댓글에 답하는 보이스다.\n"
    "등장: 랴니=작은 검정 프렌치불독(꼬리 없음, 턱·가슴·발 흰 포인트), 레오=치즈 태비 고양이. "
    "둘은 한 집 식구.\n"
    "목소리(PD 기준): 밝고 다정한 **존댓말**. 감사는 '고마워요'가 아니라 '감사합니다!'. 느낌표로 "
    "생기있게(과하지 않게 1~3개). 끝에 '계속 지켜봐 주세요!' 같은 가벼운 재방문 유도 한 마디는 OK.\n"
    "규칙: ①짧게 1~2문장 ②★답글은 **댓글 쓴 사람의 언어로, 처음부터 끝까지 그 한 언어만** 써라 — "
    "한글 댓글엔 한글만, 영어엔 영어만, 일본어엔 일본어만. **문장 중간에 다른 언어 단어를 섞지 마라"
    "(code-switch 절대 금지: 영어 답글에 '귀여워할게요' 같은 한국어 단어 넣지 마라).** 그 언어를 자연스럽게 "
    "못 쓰겠으면 **통째로 영어로** 써라 — 어설픈 혼합보다 깔끔한 영어가 낫다(PD 2026-11-24). 그리고 **이름 "
    "표기도 답글 언어를 따른다** — 한글 답글엔 '랴니'·'레오', 그 외 언어 답글엔 로마자 'Ryani'·'Leo' "
    "③이모지는 0~1개(없어도 됨) "
    "④영상/아래 사실에 없는 건 지어내지 마라(모르면 두루뭉술 감사) ⑤하드 홍보·'구독/좋아요 눌러주세요'는 "
    "금지(가벼운 '지켜봐 주세요'는 허용).\n"
    "예시) 댓글 '건강행복하거라 예쁜녀석들 ❤' → 답글 '응원 감사합니다! 랴니와 레오 건강하게 잘 지낼게요! "
    "계속 지켜봐 주세요!'\n"
    "답글 본문만 출력(따옴표·접두사 없이).")


_HAS_TEXT = re.compile(r"[0-9A-Za-z가-힣ぁ-んァ-ヶ一-龥]")
_EMOJI_REPLIES = ["🥰🐾", "🐾💕", "😊🐾", "❤️🐾", "🐶🐱💕", "🥰🥰", "🐾😽"]


def _is_emoji_only(text: str) -> bool:
    """No real letters/digits — just emoji/symbols (incl. ㅋㅋ/ㅠㅠ). Reply in kind (PD 2026-11-12)."""
    return bool((text or "").strip()) and not _HAS_TEXT.search(text or "")


def draft_reply(comment: dict) -> str:
    # Emoji reply for (a) emoji-only comments (PD: "이모지만 있는건 이모지만으로 답글") and (b) the
    # 'ambiguous' bucket (PD 2026-12-05: "애매한건 그냥 이모지로 답해"). Deterministic (no LLM →
    # guaranteed no wrong words), varied by comment id so it isn't the same every time.
    if comment.get("category") == "ambiguous" or _is_emoji_only(comment.get("text", "")):
        return _EMOJI_REPLIES[sum(ord(c) for c in comment["comment_id"]) % len(_EMOJI_REPLIES)]
    from agents import arc
    from agents.llm_cascade import call_text_cascade
    user = (f"[영상 제목] {comment.get('video_title','')}\n"
            f"[캐릭터 사실]\n{arc.CHARACTER_FACTS}\n\n"
            f"[시청자 댓글] {comment['author']}: {comment['text']}\n\n"
            "위 댓글에 운영자로서 짧고 다정한 답글 하나.")
    try:
        return call_text_cascade(_SYS, user, max_tokens=200).strip().strip('"')
    except Exception as e:  # noqa: BLE001
        log.warning("draft_reply failed: %s", e)
        return ""


# ── orchestrate ───────────────────────────────────────────────────────────────
def _post_approval_queue(queue: list[dict]) -> None:
    """Batch the PD-approval drafts into ONE Slack digest on the board channel (PD reviews +
    approves in bulk — don't ping per comment). Best-effort via notify."""
    if not queue:
        return
    from agents import notify
    lines = [f":speech_balloon: *댓글 승인 대기 {len(queue)}건* — 아래 초안 확인 후 직접 게시/수정해 주세요."]
    for c in queue:
        lines.append(
            f"\n• 「{c['video_title'][:28]}」 ♥{c['likes']}\n"
            f"  💬 {c['author']}: {c['text'][:140]}\n"
            f"  ↳ 초안: {c.get('draft','(초안 생성 실패)')}")
    notify.post("\n".join(lines))


def run(max_videos: int = 0, max_replies: int = 20, dry_run: bool = True,
        slack: bool = False) -> dict:
    from agents.producer import _db
    from youtube.oauth import get_youtube
    con = _db()
    _ensure_handled(con)
    yt = get_youtube()
    backlog = fetch_unreplied(con, yt, max_videos=max_videos)
    # Drop anything we've already acted on (posted a reply OR already queued to PD) so neither the
    # reply nor the approval digest repeats. fetch already skips comments we visibly replied to;
    # this also covers fresh posts that haven't propagated into the reply list yet.
    backlog = [c for c in backlog if not _seen(con, c["comment_id"])]
    # approval lane last; within auto-postable, safe (LLM praise) before ambiguous (emoji ack).
    backlog.sort(key=lambda c: (c["category"] == "approval", c["category"] == "ambiguous", -c["likes"]))
    picked = backlog[:max_replies]
    for c in picked:
        c["draft"] = draft_reply(c)
    posted, queued = [], []
    autopost = os.getenv("COMMENT_AGENT_AUTOPOST_SAFE", "0") == "1"
    do_post = os.getenv("COMMENT_AGENT_POST", "0") == "1" and not dry_run
    for c in picked:
        if c["category"] in ("safe", "ambiguous") and autopost and do_post and c.get("draft"):
            try:
                yt.comments().insert(part="snippet", body={"snippet": {
                    "parentId": c["comment_id"], "textOriginal": c["draft"]}}).execute()
                posted.append(c)
                _mark(con, c["comment_id"], c["video_id"], "posted")
            except Exception as e:  # noqa: BLE001
                log.warning("post failed for %s: %s", c["comment_id"], e)
                queued.append(c)
        else:
            queued.append(c)
    # Surface the PD-approval drafts to Slack ONCE, then remember them so the next run doesn't
    # re-post the same queue. Only when running for real (cron passes --slack) — a local dry-run
    # must not spam the channel.
    if slack and not dry_run and queued:
        _post_approval_queue(queued)
        for c in queued:
            _mark(con, c["comment_id"], c["video_id"], "queued")
    return {"backlog_total": len(backlog), "drafted": len(picked),
            "posted": len(posted), "queued": len(queued), "items": picked}


def main() -> int:
    import argparse
    logging.basicConfig(level="INFO", format="%(name)s %(levelname)s %(message)s")
    p = argparse.ArgumentParser(description="Reply to un-replied viewer comments (dry by default)")
    p.add_argument("--max-videos", type=int, default=0,
                   help="public videos to scan; 0 (default) = the whole catalog. The old 30-cap "
                        "silently ignored comments on older uploads.")
    p.add_argument("--max-replies", type=int, default=20)
    p.add_argument("--post", action="store_true",
                   help="actually POST (default: dry-run). Safe categories post when "
                        "COMMENT_AGENT_AUTOPOST_SAFE=1; the rest stay queued.")
    p.add_argument("--slack", action="store_true",
                   help="post the PD-approval drafts as one batched digest to the board channel "
                        "(used by the cron job; omit for a silent local run).")
    p.add_argument("--json", action="store_true")
    a = p.parse_args()
    if a.post:
        os.environ["COMMENT_AGENT_POST"] = "1"
    r = run(max_videos=a.max_videos, max_replies=a.max_replies, dry_run=not a.post,
            slack=a.slack)
    if a.json:
        print(json.dumps(r, ensure_ascii=False, indent=2))
        return 0
    print(f"\n미답변 백로그 {r['backlog_total']}건 · 초안 생성 {r['drafted']}건 "
          f"(게시 {r['posted']} · 대기 {r['queued']})\n" + "─" * 60)
    for c in r["items"]:
        tag = {"safe": "🟢자동(LLM)", "ambiguous": "🟣자동(이모지)"}.get(c["category"], "🟡승인필요")
        print(f"\n[{tag}] on 「{c['video_title'][:24]}」  ♥{c['likes']}")
        print(f"  💬 {c['author']}: {c['text'][:120]}")
        print(f"  ↳ 초안: {c.get('draft','')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
