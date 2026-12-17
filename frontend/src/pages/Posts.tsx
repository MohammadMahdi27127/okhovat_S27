import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { api, dateLabel, fa, Post, Comment } from '../api';
import { useApp } from '../context';
import { Avatar, Icon, Loading, Modal, Reveal, SubmitForm } from '../components';

function commentTime(value: string) {
  return new Intl.DateTimeFormat('fa-IR', { dateStyle: 'short', timeStyle: 'short' }).format(new Date(value));
}

function CommentsDialog({ post, close, onComment }: { post: Post; close: () => void; onComment: (postId: string) => void }) {
  const [comments, setComments] = useState<Comment[] | null>(null);
  const [reply, setReply] = useState<string | null>(null);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const sending = useRef(false);
  const { toast } = useApp();
  const load = async () => setComments(await api<Comment[]>('posts/' + post.id + '/comments/'));
  useEffect(() => { load().catch(e => toast(e.message)); }, [post.id]);

  async function toggleLike(target: Comment) {
    const active = !target.liked;
    const apply = (value: boolean) => setComments(list => list && list.map(c => c.id === target.id
      ? { ...c, liked: value, likes: Math.max(0, target.likes + (value ? 1 : -1)) } : c));
    apply(active);
    try { await api('comments/' + target.id + '/like/', 'PUT', { active }); }
    catch (e) { apply(target.liked); setError((e as Error).message); }
  }

  async function send(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (sending.current) return;
    const body = text.trim();
    if (!body) { setError('متن دیدگاه را بنویس.'); return; }
    sending.current = true; setBusy(true); setError('');
    try {
      const created = await api<Comment>('posts/' + post.id + '/comments/', 'POST', { text: body, parent: reply });
      setComments(list => [...(list || []), created]);
      setText(''); setReply(null);
      onComment(post.id);
    } catch (e) {
      // The typed text stays in the box so the member can retry without retyping.
      setError((e as Error).message);
    } finally { sending.current = false; setBusy(false); }
  }

  return <Modal title="دیدگاه‌ها" close={close}>
    {comments ? comments.map(c => <article key={c.id} className={'comment-item ' + (c.parent ? 'reply-item' : '')}>
      <b>{c.name}</b><p>{c.text}</p><small className="comment-time">{commentTime(c.createdAt)}</small>
      <button className="link" aria-pressed={c.liked} onClick={() => toggleLike(c)}><Icon name="heart" /> {fa(c.likes)}</button>
      {!c.parent && <button className="link" onClick={() => setReply(c.id)}>پاسخ</button>}
    </article>) : <Loading />}
    {reply && <button className="link" onClick={() => setReply(null)}>لغو پاسخ</button>}
    <form className="comment-form" onSubmit={send}>
      <label className="field"><span>{reply ? 'پاسخ تو' : 'دیدگاهت را بنویس'}</span>
        <textarea name="text" required maxLength={2000} value={text} onChange={e => setText(e.target.value)} />
      </label>
      {error && <p className="login-error" role="alert">{error}</p>}
      <button className="btn full" type="submit" disabled={busy}>{busy ? 'در حال ارسال…' : 'ارسال دیدگاه'}</button>
    </form>
  </Modal>;
}

const like = (post: Post, active: boolean) => ({ liked: active, likes: Math.max(0, post.likes + (active ? 1 : -1)) });
const recommend = (post: Post, active: boolean) => ({
  recommended: active, recommends: Math.max(0, (post.recommends || 0) + (active ? 1 : -1)),
});

export function PostsPage() {
  const { data, user, refresh, toast } = useApp();
  const [params] = useSearchParams();
  const [tab, setTab] = useState('all');
  const [type, setType] = useState(params.get('type') || 'همه');
  const [items, setItems] = useState<Post[]>([]);
  const [page, setPage] = useState(1);
  const [more, setMore] = useState(false);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState('');
  const [comment, setComment] = useState<Post | null>(null);
  const [author, setAuthor] = useState<Post | null>(null);
  const [moderate, setModerate] = useState<Post | null>(null);
  const [pending, setPending] = useState<string[]>([]);
  const inFlight = useRef(new Set<string>());
  const itemsRef = useRef<Post[]>([]);
  const sentViews = useRef(new Set<string>());

  const load = async () => {
    setBusy(true); setError('');
    try {
      const result = await api<{ results: Post[]; more: boolean }>('posts/?' + new URLSearchParams({ tab, type, page: String(page), ...(params.get('id') ? { id: params.get('id')! } : {}) }));
      setItems(result.results); setMore(result.more);
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  useEffect(() => { load(); }, [tab, type, page, params]);
  useEffect(() => { itemsRef.current = items; }, [items]);

  const patch = (id: string, values: Partial<Post>) =>
    setItems(list => list.map(p => (p.id === id ? { ...p, ...values } : p)));

  const vote = async (post: Post, kind: 'like' | 'recommend' | 'bookmark', active: boolean) => {
    const key = post.id + ':' + kind;
    if (inFlight.current.has(key)) return; // Serializes rapid clicks so the counter never drifts.
    inFlight.current.add(key);
    setPending(list => [...list, key]);
    const optimistic = kind === 'like' ? like(post, active) : kind === 'recommend' ? recommend(post, active) : { bookmarked: active };
    patch(post.id, optimistic);
    try {
      await api('posts/' + post.id + '/votes/' + kind + '/', 'PUT', { active });
    } catch (e) {
      // Roll back only the fields this request owns; other interactions stay untouched.
      patch(post.id, kind === 'like' ? { liked: post.liked, likes: post.likes }
        : kind === 'recommend' ? { recommended: post.recommended, recommends: post.recommends }
          : { bookmarked: post.bookmarked });
      toast((e as Error).message);
    } finally {
      inFlight.current.delete(key);
      setPending(list => list.filter(item => item !== key));
    }
  };

  const recordView = useCallback(async (id: string) => {
    const target = itemsRef.current.find(p => p.id === id);
    if (!target || target.viewed || sentViews.current.has(id)) return;
    sentViews.current.add(id); // One attempt per post per page session; no duplicate requests.
    try {
      const result = await api<{ views: number; viewed: boolean }>('posts/' + id + '/view/', 'POST', {});
      patch(id, { views: result.views, viewed: true });
    } catch { /* A failed view is not retried, so a throttled feed never spams the API. */ }
  }, []);

  useEffect(() => {
    if (typeof IntersectionObserver === 'undefined') return;
    const observer = new IntersectionObserver(entries => {
      entries.forEach(entry => {
        if (!entry.isIntersecting) return;
        observer.unobserve(entry.target);
        const id = (entry.target as HTMLElement).dataset.postId;
        if (id) recordView(id);
      });
    }, { threshold: 0.6 });
    document.querySelectorAll<HTMLElement>('[data-post-id]').forEach(node => observer.observe(node));
    return () => observer.disconnect();
  }, [items, recordView]);

  const isPending = (id: string, kind: string) => pending.includes(id + ':' + kind);
  return <section className="community-feed">
    <header className="feed-head"><h1>پست‌ها</h1><button onClick={() => toast('به‌زودی فعال می‌شود')}><Icon name="play" /> ریلز</button><Link className="btn" to="/posts/new/"><Icon name="new" /> پست جدید</Link></header>
    <div className="feed-toolbar">{[['all', 'برای شما'], ['following', 'دنبال‌شده‌ها'], ['trending', 'پست‌های ترند شده']].map(([key, label]) =>
      <button key={key} aria-pressed={tab === key} onClick={() => { setTab(key); setPage(1); }}>{label}</button>)}
      <select aria-label="نوع پست" value={type} onChange={e => { setType(e.target.value); setPage(1); }}>{['همه', 'حلقه', 'کارگروه', 'رشد فردی', 'شخصی'].map(t => <option key={t}>{t}</option>)}</select></div>
    {error && <p className="login-error" role="alert">{error}</p>}
    {busy ? <Loading /> : items.length ? items.map(post => <Reveal key={post.id}><article className={'feed-post' + (post.coachPost ? ' coach-post' : '')} data-post-id={post.id}>
      <button className="feed-avatar" aria-label={'پروفایل ' + post.name} onClick={() => setAuthor(post)}><Avatar name={post.name} src={post.avatar} /></button>
      <div className="feed-body"><header><button onClick={() => setAuthor(post)}><strong>{post.name}</strong>{post.coachPost && <span className="coach-label">پست مربی</span>}</button><small>{post.type} · {dateLabel(post.createdAt)}</small></header>
        <h2>{post.title}</h2><p className="preserve-lines">{post.text}</p>
        {post.image && <img className="feed-media" src={post.image} loading="lazy" alt={post.title} />}
        {post.video && <video className="feed-media" src={post.video} controls playsInline preload="metadata" />}
        {post.file && <a className="link" href={post.file} download>{post.fileName || 'دریافت فایل'}</a>}
        <div className="feed-actions">
          <button aria-label="دیدگاه" onClick={() => setComment(post)}><Icon name="comment" /><span>{fa(post.comments)}</span></button>
          <button aria-label="پسندیدن" aria-pressed={post.liked} aria-busy={isPending(post.id, 'like')} disabled={isPending(post.id, 'like')} onClick={() => vote(post, 'like', !post.liked)}><Icon name="heart" /><span>{fa(post.likes)}</span></button>
          <button aria-label="پیشنهاد به مربی" aria-pressed={post.recommended} aria-busy={isPending(post.id, 'recommend')} disabled={isPending(post.id, 'recommend')} onClick={() => vote(post, 'recommend', !post.recommended)}><Icon name="star" /><span>{fa(post.recommends || 0)}</span></button>
          <button aria-label="ذخیره" aria-pressed={post.bookmarked} aria-busy={isPending(post.id, 'bookmark')} disabled={isPending(post.id, 'bookmark')} onClick={() => vote(post, 'bookmark', !post.bookmarked)}><Icon name="bookmark" /></button>
          <span className="feed-stat" aria-label={fa(post.views) + ' بازدید'}><Icon name="eye" /><span>{fa(post.views)}</span></span>
          <button aria-label="اشتراک‌گذاری" onClick={async () => { try { const url = location.origin + '/posts/?id=' + encodeURIComponent(post.id); if (navigator.share) await navigator.share({ title: post.title, url }); else { await navigator.clipboard.writeText(url); toast('نشانی کپی شد'); } } catch { /* Sharing was dismissed. */ } }}><Icon name="send" /></button>
        </div>
        {user?.is_admin && <button className="link" onClick={() => setModerate(post)}>مدیریت پست</button>}
      </div>
    </article></Reveal>) : <p className="empty">هنوز پستی در این بخش نیست.</p>}
    <div className="feed-pagination">{page > 1 && <button className="btn soft" onClick={() => setPage(page - 1)}>صفحهٔ قبل</button>}{more && <button className="btn soft" onClick={() => setPage(page + 1)}>صفحهٔ بعد</button>}</div>
    {comment && <CommentsDialog post={comment} close={() => setComment(null)} onComment={postId => patch(postId, { comments: (itemsRef.current.find(p => p.id === postId)?.comments || 0) + 1 })} />}
    {author && <Modal title={author.name} close={() => setAuthor(null)}><div className="author-profile"><Avatar name={author.name} src={author.avatar} /><h2>{author.name}</h2>
      {author.authorId !== user?.code && <button className="btn" onClick={async () => { try { await api('follows/' + author.authorId + '/', 'PUT', { active: !data?.following.includes(author.authorId) }); await refresh(); } catch (e) { toast((e as Error).message); } }}>{data?.following.includes(author.authorId) ? 'دنبال می‌کنی' : 'دنبال کردن'}</button>}</div></Modal>}
    {moderate && <Modal title="مدیریت پست" close={() => setModerate(null)}><p>پست «{moderate.title}»</p><SubmitForm label="تأیید حذف پست" onSubmit={async () => { await api('posts/' + moderate.id + '/', 'DELETE'); await load(); setModerate(null); }}><p>این پست از نمایش عمومی حذف می‌شود.</p></SubmitForm>
      <SubmitForm label="تعلیق نویسنده" onSubmit={async f => { await api('admin/members/' + moderate.authorId + '/suspend/', 'POST', { days: Number(f.get('days')) }); setModerate(null); toast('تعلیق ثبت شد'); }}>
        <label className="field">مدت تعلیق<select name="days"><option value="1">یک روز</option><option value="3">سه روز</option></select></label>
      </SubmitForm></Modal>}
  </section>;
}
