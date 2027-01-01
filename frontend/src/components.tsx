import { useEffect, useRef, useState, ReactNode, FormEvent, PointerEvent as ReactPointerEvent, useCallback } from 'react';
import { motion, useReducedMotion, useSpring } from 'framer-motion';
import { Home, Newspaper, Plus, Bell, Moon, Sun, LogOut, Heart, MessageCircle, Bookmark, Send, Star, Users, Trash2, X, Check, Upload, Play, ArrowRight, Search, Camera, BookOpen, Dumbbell, Sprout, CircleHelp, Eye, EyeOff, GraduationCap } from 'lucide-react';
import { useApp } from './context';
import { api, upload, gregorianToJalali, jalaliToGregorian, jalaliMonthLength, JALALI_MONTHS, jalaliToday, fa } from './api';

const glyphs = { home: Home, posts: Newspaper, new: Plus, bell: Bell, moon: Moon, sun: Sun, logout: LogOut,
  heart: Heart, comment: MessageCircle, bookmark: Bookmark, send: Send, star: Star, users: Users,
  trash: Trash2, close: X, check: Check, upload: Upload, play: Play, arrow: ArrowRight, search: Search,
  camera: Camera, book: BookOpen, sport: Dumbbell, study: GraduationCap, growth: Sprout, help: CircleHelp,
  eye: Eye, eyeOff: EyeOff };
const assets: Record<string, string> = { growth: 'growth', sport: 'dumbbell', book: 'reading', profile: 'profile',
  support: 'support', plans: 'plans', sleep: 'sleep', game: 'game', social: 'social', leisureSport: 'leisure-sport' };
export function Icon({ name }: { name: string }) {
  if (assets[name]) return <img className="asset-icon" src={'/assets/icon-' + assets[name] + '.png'} alt="" aria-hidden="true" />;
  const Glyph = glyphs[name as keyof typeof glyphs] || CircleHelp;
  return <Glyph aria-hidden="true" size={21} />;
}
// Years and calendar digits must not get a thousands separator (۱۴۰۵, not ۱٬۴۰۵).
const faPlain = new Intl.NumberFormat('fa-IR', { useGrouping: false });
export const spring = { type: 'spring' as const, stiffness: 420, damping: 28, mass: 0.7 };
export const springSoft = { type: 'spring' as const, stiffness: 210, damping: 20, mass: 0.9 };

export function Reveal({ children, className = '' }: { children: ReactNode; className?: string }) {
  const reduced = useReducedMotion();
  return <motion.div className={className} initial={reduced ? false : { opacity: 0, y: 30, filter: 'blur(6px)' }}
    whileInView={{ opacity: 1, y: 0, filter: 'blur(0px)' }} viewport={{ once: true, amount: 0.05 }}
    transition={{ duration: reduced ? 0 : .58, ease: [.22, 1, .36, 1] }}>{children}</motion.div>;
}

/** Wraps a card in a pointer-tracking 3D tilt with a glass glare highlight. */
export function Tilt({ children, className = '', max = 7 }: { children: ReactNode; className?: string; max?: number }) {
  const reduced = useReducedMotion();
  const wrap = useRef<HTMLDivElement>(null);
  const rx = useSpring(0, { stiffness: 180, damping: 18, mass: 0.6 });
  const ry = useSpring(0, { stiffness: 180, damping: 18, mass: 0.6 });
  const move = useCallback((event: ReactPointerEvent<HTMLDivElement>) => {
    if (reduced || event.pointerType === 'touch') return;
    const el = wrap.current; if (!el) return;
    const rect = el.getBoundingClientRect();
    const px = (event.clientX - rect.left) / rect.width - 0.5;
    const py = (event.clientY - rect.top) / rect.height - 0.5;
    ry.set(px * max * 2);
    rx.set(-py * max * 2);
    el.style.setProperty('--mx', `${(px + 0.5) * 100}%`);
    el.style.setProperty('--my', `${(py + 0.5) * 100}%`);
  }, [max, reduced, rx, ry]);
  const leave = useCallback(() => { rx.set(0); ry.set(0); }, [rx, ry]);
  return <div ref={wrap} className="tilt-wrap" onPointerMove={move} onPointerLeave={leave}
    onPointerCancel={leave} style={{ '--tilt-max': `${max}deg` } as React.CSSProperties}>
    <motion.div className={'tilt-inner ' + className} style={reduced ? undefined : { rotateX: rx, rotateY: ry }}>
      {children}
    </motion.div>
  </div>;
}

/** Glass segmented control whose active pill morphs between options. */
export function Tabs<T extends string>({ items, value, onChange, idPrefix, className = '' }: {
  items: { value: T; label: string; icon?: ReactNode }[];
  value: T; onChange: (value: T) => void; idPrefix: string; className?: string;
}) {
  return <div className={'tabs ' + className}>
    {items.map(item => {
      const active = item.value === value;
      return <button key={item.value} type="button" aria-pressed={active}
        className={'tab' + (active ? ' active' : '')} onClick={() => onChange(item.value)}>
        {active && <motion.span layoutId={'tab-pill-' + idPrefix} className="tab-pill" transition={spring} />}
        <span className="tab-label">{item.icon}{item.label}</span>
      </button>;
    })}
  </div>;
}
export function Avatar({ name, src }: { name: string; src?: string }) {
  return <span className="avatar">{src ? <img src={src} alt={name} /> : name.split(' ').slice(0, 2).map(n => n[0]).join('')}</span>;
}
export function Title({ title, subtitle, extra }: { title: string; subtitle?: string; extra?: ReactNode }) {
  return <div className="page-title"><div><h1>{title}</h1>{subtitle && <p>{subtitle}</p>}</div>{extra}</div>;
}
export function Loading({ label = 'در حال بارگذاری…' }: { label?: string }) {
  return <div className="section-loading" role="status"><span className="loading-ring" />{label}</div>;
}
export function Modal({ title, close, children }: { title: string; close: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => { const el = ref.current; if (el && !el.open) el.showModal(); }, []);
  return <dialog ref={ref} onCancel={event => { event.preventDefault(); close(); }} aria-label={title}
    onClick={event => {
      const el = ref.current;
      if (!el || event.target !== el) return;
      // Only a click on the backdrop (outside the dialog box) dismisses it;
      // clicks on the dialog's own padding must not close the form.
      const rect = el.getBoundingClientRect();
      const inside = event.clientX >= rect.left && event.clientX <= rect.right && event.clientY >= rect.top && event.clientY <= rect.bottom;
      if (!inside) close();
    }}>
    <button type="button" className="close" aria-label="بستن" onClick={close}><Icon name="close" /></button>
    <h2>{title}</h2>{children}
  </dialog>;
}
export function SubmitForm({ children, onSubmit, label = 'ذخیره', className = '' }: {
  children: ReactNode; onSubmit: (data: FormData) => Promise<void>; label?: string; className?: string;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const reduced = useReducedMotion();
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const data = new FormData(event.currentTarget);
    setBusy(true); setError('');
    try { await onSubmit(data); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  return <form className={className} onSubmit={submit}>
    {children}
    {error && <p className="login-error" role="alert">{error}</p>}
    <motion.button disabled={busy} className="btn full" type="submit"
      whileHover={reduced || busy ? undefined : { y: -2, scale: 1.02 }}
      whileTap={reduced || busy ? undefined : { scale: 0.96 }} transition={spring}>
      {busy ? 'در حال ثبت…' : label}
    </motion.button>
  </form>;
}
export function Field({ label, name, value, type = 'text', required = false, maxLength = 2000, autoComplete, inputMode, placeholder }: {
  label: string; name: string; value?: string | number; type?: string; required?: boolean; maxLength?: number;
  autoComplete?: string; inputMode?: 'text' | 'numeric' | 'decimal' | 'tel' | 'email' | 'search' | 'url' | 'none'; placeholder?: string;
}) {
  return <label className="field"><span>{label}</span>{type === 'textarea'
    ? <textarea name={name} defaultValue={value} required={required} maxLength={maxLength} placeholder={placeholder} />
    : <input name={name} type={type} defaultValue={value} required={required} maxLength={maxLength}
      autoComplete={autoComplete} inputMode={inputMode} placeholder={placeholder} />}</label>;
}
export function FilePicker({ name, accept, label = 'عکس یا فایل را انتخاب کن', existing }: { name: string; accept?: string; label?: string; existing?: string }) {
  const [filename, setFilename] = useState(existing || '');
  return <label className="upload-zone">
    <Icon name="upload" /><strong>{label}</strong><small>حداکثر ۱۰ مگابایت</small>
    <input type="file" name={name} accept={accept} onChange={e => setFilename(e.target.files?.[0]?.name || existing || '')} />
    {filename && <span className="upload-filename">{filename}</span>}
  </label>;
}
export function PlanDialog({ close }: { close: () => void }) {
  const { data, refresh, toast } = useApp();
  const [tab, setTab] = useState('sport');
  const current = data?.preferences.personalStatus;
  return <Modal title="برنامه و مطالعهٔ من" close={close}>
    <Tabs idPrefix="plan" value={tab} onChange={setTab} items={[
      { value: 'sport', label: 'برنامهٔ ورزشی', icon: <Icon name="sport" /> },
      { value: 'book', label: 'کتاب در حال مطالعه', icon: <Icon name="book" /> },
    ]} />
    <SubmitForm onSubmit={async form => {
      await api('profile/status/', 'PUT', {
        sportPlan: form.get('sportPlan'), currentBook: form.get('currentBook'),
      });
      await refresh(); toast('وضعیت من ذخیره شد'); close();
    }} label="ذخیرهٔ وضعیت من">
      <div hidden={tab !== 'sport'}><Field name="sportPlan" label="برنامهٔ ورزشی" type="textarea" value={current?.sportPlan} /></div>
      <div hidden={tab !== 'book'}><Field name="currentBook" label="نام کتاب در حال مطالعه" value={current?.currentBook} maxLength={300} /></div>
    </SubmitForm>
  </Modal>;
}
export function AvatarUpload() {
  const { user, data, refresh, toast } = useApp();
  return <label className="profile-avatar-control">
    <Avatar name={user!.name} src={data?.preferences.avatar} />
    <span className="avatar-camera"><Icon name="camera" /></span>
    <input className="sr-only" aria-label="بارگذاری آواتار" type="file" accept="image/*" onChange={async e => {
      try {
        const result = await upload(e.target.files?.[0], 'avatar');
        if (result) { await api('profile/avatar/', 'PUT', { url: result.url }); await refresh(); }
      } catch (error) { toast((error as Error).message); }
    }} />
  </label>;
}
// ============================================
// Dark Theme Components - Ring Ranking, Attendance, Workgroup Cards
// ============================================

/** 1) Ring Ranking Component
 * Displays loops ranked with podium for top 3 and cards for rest.
 /**
 * Ring Ranking Component
 * Data structure matches API response from /api/rankings/
 * API returns: { name, attendance, coach, activity, total }
 */
export type RingRankingData = {
  name: string;
  total: number;
  coach: number;
  attendance: number | null;
  activity?: number;
};

export function RingRanking({
  rings,
  userRing,
  user,
  ringGrades,
  loading,
  error,
}: {
  rings: RingRankingData[];
  userRing: string | null;
  user: { name: string } | null;
  /** Optional: pre-fetched ring grades from state for coach score */
  ringGrades?: Record<string, number>;
  loading?: boolean;
  error?: string;
}) {
  const percent = (n: number) => new Intl.NumberFormat('fa-IR').format(n);
  
  if (loading) {
    return (
      <div className="dark-component">
        <div className="component-loading">
          <span className="loading-ring" />
          <span>در حال بارگذاری رده‌بندی…</span>
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="dark-component">
        <div className="component-error">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <circle cx="12" cy="12" r="10" />
            <line x1="12" y1="8" x2="12" y2="12" />
            <line x1="12" y1="16" x2="12.01" y2="16" />
          </svg>
          <p>{error}</p>
        </div>
      </div>
    );
  }

  if (!rings || rings.length === 0) {
    return (
      <div className="dark-component">
        <div className="component-empty">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <circle cx="12" cy="12" r="10" />
            <path d="M8 15s1.5-2 4-2 4 2 4 2" />
            <line x1="9" y1="9" x2="9.01" y2="9" />
            <line x1="15" y1="9" x2="15.01" y2="9" />
          </svg>
          <p>هنوز رده‌بندی ثبت نشده است.</p>
        </div>
      </div>
    );
  }

  // Calculate rankings with tie handling
  const maxScore = Math.max(...rings.map(r => r.total), 0);
  
  // Assign ranks considering ties
  const rankedRings = rings.map((ring, idx) => {
    const prevRing = rings[idx - 1];
    const rank = idx === 0 || prevRing!.total !== ring.total ? idx + 1 : idx;
    return { ...ring, rank };
  });

  const topThree = rankedRings.slice(0, 3);
  const restRings = rankedRings.slice(3);

  // Find user's ring info
  const userRingInfo = userRing ? rankedRings.find(r => r.name === userRing) : null;
  const hasUserRing = !!userRingInfo;

  // Get coach score: prefer from API data, fallback to ringGrades prop
  const getCoachScore = (ringName: string) => {
    const ring = rings.find(r => r.name === ringName);
    if (ring && ring.coach !== undefined) return ring.coach;
    return ringGrades?.[ringName] ?? 0;
  };

  const getGapToAbove = (ringInfo: typeof userRingInfo) => {
    if (!ringInfo) return null;
    // Ties share a rank, so "rank - 1" may not exist; use the nearest strictly higher score.
    const above = rankedRings.filter(r => r.total > ringInfo.total).sort((a, b) => a.total - b.total)[0];
    return above ? above.total - ringInfo.total : null;
  };

  return (
    <div className="dark-component">
      <div className="ring-ranking">
        <h2>رده‌بندی حلقه‌ها</h2>

        {/* Podium for top 3 */}
        {topThree.length > 0 && (
          <div className="ring-podium">
            {topThree.map((ring, idx) => {
              const place = idx === 0 ? 'first' : idx === 1 ? 'second' : 'third';
              const order = idx === 0 ? 1 : idx === 1 ? 0 : 2;
              return (
                <div
                  key={ring.name}
                  className={`podium-place ${place}`}
                  style={{ order }}
                >
                  <div className="podium-rank">{ring.rank}</div>
                  <div className="podium-name">{ring.name}</div>
                  <div className="podium-score">{percent(ring.total)} امتیاز</div>
                </div>
              );
            })}
          </div>
        )}

        {/* Rest of rings as cards */}
        {restRings.length > 0 && (
          <div className="ring-list">
            {restRings.map(ring => {
              const isUserRing = ring.name === userRing;
              const barPercent = maxScore > 0 ? (ring.total / maxScore) * 100 : 0;
              
              return (
                <div key={ring.name} className={`ring-item ${isUserRing ? 'user-ring' : ''}`}>
                  <div className="rank-num">{ring.rank}</div>
                  <div className="ring-info">
                    <div className="ring-name">
                      {ring.name}
                      {isUserRing && (
                        <span className="user-ring-badge">حلقهٔ من</span>
                      )}
                    </div>
                    <div className="ring-score">{percent(ring.total)} امتیاز</div>
                  </div>
                  <div className="ring-bar-container">
                    <div className="ring-bar">
                      <div
                        className={`ring-bar-fill ${maxScore === 0 ? 'empty' : barPercent >= 75 ? 'gold' : barPercent >= 50 ? 'mint' : 'coral'}`}
                        style={{ width: `${barPercent}%` }}
                      />
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}

        {/* Coach info / Gap info - only if user has a ring */}
        {hasUserRing && (
          <div className="ring-coach-info">
            {userRingInfo!.rank === 1 ? (
              <p className="first-place-msg">حلقهٔ شما اول است 🎉</p>
            ) : (
              <>
                <p>
                  امتیاز مربی: <strong>{percent(getCoachScore(userRing!))}</strong>
                </p>
                {getGapToAbove(userRingInfo) !== null && (
                  <p>
                    فاصله تا رتبهٔ بالاتر: <strong>{percent(getGapToAbove(userRingInfo)!)}</strong> امتیاز
                  </p>
                )}
              </>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

/** Attendance Card Component
 * Data structure matches API response from /api/attendance (via context)
 * and local state from Profile page
 */
export type AttendanceData = {
  status: string;
  percent?: number | null | undefined;
  ring?: string;
  peers?: { name: string; percent: number | null | undefined }[];
  checked?: string;
};

export function AttendanceCard({
  attendance,
  ringTitle,
  loading,
  error,
}: {
  attendance: AttendanceData | null;
  ringTitle: string;
  loading?: boolean;
  error?: string;
}) {
  const percent = (n: number | null | undefined) =>
    n == null ? 'ثبت نشده' : new Intl.NumberFormat('fa-IR').format(n) + '٪';

  const formatDate = (iso: string) => {
    try {
      return new Date(iso).toLocaleDateString('fa-IR', {
        year: 'numeric',
        month: 'long',
        day: 'numeric',
      });
    } catch {
      return iso;
    }
  };

  const getColorClass = (p: number | null | undefined): string => {
    if (p == null) return 'none';
    if (p >= 75) return 'high';
    if (p >= 50) return 'medium';
    return 'low';
  };

  if (loading) {
    return (
      <div className="dark-component">
        <div className="component-loading">
          <span className="loading-ring" />
          <span>در حال بارگذاری حضور…</span>
        </div>
      </div>
    );
  }

  if (error || !attendance || attendance.status !== 'ok') {
    const errorMsg =
      error ||
      (attendance?.status === 'missing_column'
        ? 'ستون درصد حضور در شیت پذیرش پیدا نشد.'
        : attendance?.status === 'unknown_code'
        ? 'کد گروهی در شیت پذیرش پیدا نشد.'
        : attendance?.status === 'unavailable'
        ? 'دریافت درصد حضور ممکن نشد.'
        : 'اطلاعات حضور در دسترس نیست.');

    return (
      <div className="dark-component">
        <div className="component-error">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <circle cx="12" cy="12" r="10" />
            <line x1="12" y1="8" x2="12" y2="12" />
            <line x1="12" y1="16" x2="12.01" y2="16" />
          </svg>
          <p>{errorMsg}</p>
        </div>
      </div>
    );
  }

  const peers = attendance.peers || [];
  const sortedPeers = [...peers].sort((a, b) => (b.percent ?? -1) - (a.percent ?? -1));
  const userRank = peers.filter(p => (p.percent ?? -1) > (attendance.percent ?? -1)).length + 1;
  const totalMembers = peers.length + 1; // user + peers

  return (
    <div className="dark-component">
      <div className="attendance-card">
        <h2>درصد حضور</h2>

        {/* Header with user stats */}
        <div className="attendance-header">
          <div className="attendance-summary">
            <div>
              <div className="ring-title">{ringTitle}</div>
              <div className="attendance-rank">
                رتبهٔ {new Intl.NumberFormat('fa-IR').format(userRank)} از {new Intl.NumberFormat('fa-IR').format(totalMembers)}
              </div>
            </div>
            <div className="attendance-percent">
              <div className={`percent-circle ${getColorClass(attendance.percent)}`}>
                {percent(attendance.percent)}
              </div>
            </div>
          </div>
          {attendance.checked && (
            <div className="attendance-checked">
              آخرین بررسی: {formatDate(attendance.checked)}
            </div>
          )}
        </div>

        {/* Peers list */}
        {sortedPeers.length > 0 && (
          <div className="attendance-peers">
            <h3>هم‌حلقه‌ای‌ها</h3>
            <div className="peers-list">
              {sortedPeers.map((peer, idx) => (
                <div key={idx} className="peer-item">
                  <span className="peer-name">{peer.name}</span>
                  <div className="peer-bar">
                    <div className="bar-track">
                      <div
                        className={`bar-fill ${getColorClass(peer.percent)}`}
                        style={{ width: `${peer.percent ?? 0}%` }}
                      />
                    </div>
                    <span className={`percent-text ${getColorClass(peer.percent)}`}>
                      {percent(peer.percent)}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

/** 3) Workgroup Card Component
 * Reusable card for displaying workgroup content.
 * Supports image, HTML, meeting, and announcement types.
 */
export type WorkgroupCardData = {
  id: string;
  team: string;
  card_type: string;
  title: string;
  body?: string | null;
  meeting_at?: string | null;
  image?: string | null;
  html_file?: string | null;
};

export function WorkgroupCard({
  card,
  onManage,
  showManageButton = false,
}: {
  card: WorkgroupCardData;
  onManage?: () => void;
  showManageButton?: boolean;
}) {
  const [expanded, setExpanded] = useState(false);

  const formatMeetingTime = (iso: string) => {
    try {
      return new Intl.DateTimeFormat('fa-IR', {
        dateStyle: 'full',
        timeStyle: 'short',
      }).format(new Date(iso));
    } catch {
      return iso;
    }
  };

  const cardTypeLabels: Record<string, string> = {
    announcement: 'اطلاعیه',
    meeting: 'جلسه',
    image: 'تصویر',
    html: 'صفحهٔ HTML',
    debtors: 'بدهکاران',
    wanted: 'وانتد',
    offenders: 'متخلفین',
    gym_offenders: 'متخلفین باشگاه',
  };

  const getCardIcon = () => {
    switch (card.card_type) {
      case 'image':
        return (
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <rect x="3" y="3" width="18" height="18" rx="2" ry="2" />
            <circle cx="8.5" cy="8.5" r="1.5" />
            <polyline points="21 15 16 10 5 21" />
          </svg>
        );
      case 'meeting':
        return (
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <rect x="3" y="4" width="18" height="18" rx="2" ry="2" />
            <line x1="16" y1="2" x2="16" y2="6" />
            <line x1="8" y1="2" x2="8" y2="6" />
            <line x1="3" y1="10" x2="21" y2="10" />
          </svg>
        );
      case 'html':
        return (
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <polyline points="16 18 22 12 16 6" />
            <polyline points="8 6 2 12 8 18" />
          </svg>
        );
      default:
        return (
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
            <polyline points="14 2 14 8 20 8" />
            <line x1="16" y1="13" x2="8" y2="13" />
            <line x1="16" y1="17" x2="8" y2="17" />
            <polyline points="10 9 9 9 8 9" />
          </svg>
        );
    }
  };

  const isLongContent = card.body && card.body.length > 200;

  return (
    <Tilt className="workgroup-card" max={5}>
      {/* Header */}
      <div className="workgroup-card-header">
        <div className="team-icon">{getCardIcon()}</div>
        <div className="team-info">
          <div className="team-name">{card.team}</div>
          <div className="card-type">
            {cardTypeLabels[card.card_type] || card.title}
          </div>
        </div>
      </div>

      {/* Title */}
      <div className="workgroup-card-title">{card.title}</div>

      {/* Content based on type */}
      <div className={`workgroup-card-content ${expanded ? 'expanded' : ''}`}>
        {card.card_type === 'image' && card.image && (
          <img src={card.image} alt={card.title} />
        )}

        {card.card_type === 'html' && card.html_file && (
          <iframe
            src={card.html_file}
            sandbox="allow-same-origin"
            title={card.title}
            loading="lazy"
            referrerPolicy="no-referrer"
          />
        )}

        {card.card_type === 'meeting' && (
          <div className="workgroup-meeting">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
              <circle cx="12" cy="12" r="10" />
              <polyline points="12 6 12 12 16 14" />
            </svg>
            <span>
              {card.meeting_at
                ? formatMeetingTime(card.meeting_at)
                : 'زمان جلسه ثبت نشده است.'}
            </span>
          </div>
        )}

        {(card.card_type === 'announcement' || !['image', 'html', 'meeting'].includes(card.card_type)) && (
          card.body && <p>{card.body}</p>
        )}
      </div>

      {/* Expand/Collapse button for long content */}
      {isLongContent && (
        <button type="button" className="expand-btn" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
          {expanded ? (
            <>
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" style={{ width: 16, height: 16 }}>
                <polyline points="18 15 12 9 6 15" />
              </svg>
              بستن
            </>
          ) : (
            <>
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" style={{ width: 16, height: 16 }}>
                <polyline points="6 9 12 15 18 9" />
              </svg>
              مشاهدهٔ کامل
            </>
          )}
        </button>
      )}

      {/* Manage button - only shown if user has permission */}
      {showManageButton && onManage && (
        <div className="workgroup-manage-btn">
          <button type="button" className="btn" onClick={onManage}>
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" style={{ width: 16, height: 16 }}>
              <path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7" />
              <path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z" />
            </svg>
            مدیریت کارت کارگروه
          </button>
        </div>
      )}
    </Tilt>
  );
}

/** Workgroup Cards Grid Container
 * Displays all workgroup cards in responsive grid.
 */
export function WorkgroupCardsGrid({
  cards,
  onManage,
  canManage,
  loading,
  error,
}: {
  cards: WorkgroupCardData[];
  onManage?: (card: WorkgroupCardData) => void;
  canManage?: boolean;
  loading?: boolean;
  error?: string;
}) {
  if (loading) {
    return (
      <div className="dark-component">
        <div className="component-loading">
          <span className="loading-ring" />
          <span>در حال بارگذاری کارت‌ها…</span>
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="dark-component">
        <div className="component-error">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <circle cx="12" cy="12" r="10" />
            <line x1="12" y1="8" x2="12" y2="12" />
            <line x1="12" y1="16" x2="12.01" y2="16" />
          </svg>
          <p>{error}</p>
        </div>
      </div>
    );
  }

  if (!cards || cards.length === 0) {
    return (
      <div className="dark-component">
        <div className="component-empty">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <rect x="3" y="3" width="18" height="18" rx="2" ry="2" />
            <line x1="9" y1="9" x2="15" y2="15" />
            <line x1="15" y1="9" x2="9" y2="15" />
          </svg>
          <p>هنوز کارتی برای کارگروه‌ها منتشر نشده است.</p>
        </div>
      </div>
    );
  }

  return (
    <div className="dark-component">
      <div className="workgroup-cards-grid">
        {cards.map(card => (
          <WorkgroupCard
            key={card.id}
            card={card}
            onManage={canManage ? () => onManage?.(card) : undefined}
            showManageButton={canManage}
          />
        ))}
      </div>
    </div>
  );
}

/** Jalali (Solar Hijri) date picker with a popup calendar grid.
 *  `value` and `onChange` use ISO Gregorian strings (YYYY-MM-DD) for API compatibility. */
export function JalaliDatePicker({ value, onChange, min, max, label }: {
  value: string; onChange: (iso: string) => void; min?: string; max?: string; label?: string;
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const [jy, jm] = (() => {
    const d = new Date(value + 'T12:00:00');
    return gregorianToJalali(d.getFullYear(), d.getMonth() + 1, d.getDate());
  })();
  const [viewY, setViewY] = useState(jy);
  const [viewM, setViewM] = useState(jm);

  useEffect(() => {
    function onDoc(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    }
    function onKey(e: KeyboardEvent) {
      if (e.key === 'Escape') setOpen(false);
    }
    document.addEventListener('mousedown', onDoc);
    document.addEventListener('keydown', onKey);
    return () => { document.removeEventListener('mousedown', onDoc); document.removeEventListener('keydown', onKey); };
  }, []);

  // Re-open the calendar on the selected month even if the value changed from outside.
  useEffect(() => {
    if (!open) return;
    const d = new Date(value + 'T12:00:00');
    const [y, m] = gregorianToJalali(d.getFullYear(), d.getMonth() + 1, d.getDate());
    setViewY(y); setViewM(m);
  }, [open, value]);

  function clampIso(iso: string): string | null {
    if (min && iso < min) return min;
    if (max && iso > max) return max;
    return iso;
  }
  function pickDay(day: number) {
    const iso = jalaliToGregorian(viewY, viewM, day)
      .map((n, i) => i === 0 ? String(n) : String(n).padStart(2, '0')).join('-');
    const clamped = clampIso(iso);
    if (clamped) onChange(clamped);
    setOpen(false);
  }
  function prevMonth() {
    if (viewM === 1) { setViewM(12); setViewY(y => y - 1); }
    else setViewM(m => m - 1);
  }
  function nextMonth() {
    if (viewM === 12) { setViewM(1); setViewY(y => y + 1); }
    else setViewM(m => m + 1);
  }
  const len = jalaliMonthLength(viewY, viewM);
  // Weekday of the first day: Saturday = 0 (Jalali week starts Saturday)
  const firstWeekday = (() => {
    const [gy, gm] = jalaliToGregorian(viewY, viewM, 1);
    const d = new Date(gy, gm - 1, 1);
    const jsDay = d.getDay(); // 0=Sun..6=Sat
    return (jsDay + 1) % 7; // convert so Sat=0
  })();
  const cells: (number | null)[] = [
    ...Array(firstWeekday).fill(null),
    ...Array.from({ length: len }, (_, i) => i + 1),
  ];
  const [todayY, todayM, todayD] = jalaliToday();
  const selectedJ = gregorianToJalali(
    new Date(value + 'T12:00:00').getFullYear(),
    new Date(value + 'T12:00:00').getMonth() + 1,
    new Date(value + 'T12:00:00').getDate(),
  );
  const weekdays = ['ش', 'ی', 'د', 'س', 'چ', 'پ', 'ج'];
  return (
    <div className="jalali-picker" ref={ref}>
      {label && <span className="field-label">{label}</span>}
      <button type="button" className="jalali-input" aria-haspopup="dialog" aria-expanded={open}
        aria-label={label ? undefined : 'انتخاب تاریخ'} onClick={() => setOpen(o => !o)}>
        {faPlain.format(selectedJ[0])}/{fa(Number(String(selectedJ[1]).padStart(2, '0')))}/{fa(Number(String(selectedJ[2]).padStart(2, '0')))}
        <span className="jalali-month-label">{JALALI_MONTHS[selectedJ[1] - 1]}</span>
      </button>
      {open && (
        <div className="jalali-calendar" role="dialog" aria-label="تقویم شمسی">
          <div className="jalali-cal-head">
            <button type="button" onClick={prevMonth} aria-label="ماه قبل">‹</button>
            <span>{JALALI_MONTHS[viewM - 1]} {faPlain.format(viewY)}</span>
            <button type="button" onClick={nextMonth} aria-label="ماه بعد">›</button>
          </div>
          <div className="jalali-cal-weekdays">{weekdays.map(w => <span key={w}>{w}</span>)}</div>
          <div className="jalali-cal-grid">
            {cells.map((day, i) => {
              if (day === null) return <span key={i} className="jalali-empty" />;
              const iso = jalaliToGregorian(viewY, viewM, day)
                .map((n, idx) => idx === 0 ? String(n) : String(n).padStart(2, '0')).join('-');
              const disabled = Boolean((min && iso < min) || (max && iso > max));
              const isToday = viewY === todayY && viewM === todayM && day === todayD;
              const isSelected = viewY === selectedJ[0] && viewM === selectedJ[1] && day === selectedJ[2];
              return (
                <button key={i} type="button" disabled={disabled}
                  className={'jalali-day' + (isToday ? ' today' : '') + (isSelected ? ' selected' : '') + (disabled ? ' disabled' : '')}
                  onClick={() => pickDay(day)}>
                  {fa(day)}
                </button>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}