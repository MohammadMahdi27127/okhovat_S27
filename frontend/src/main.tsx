import React, { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter, Link, Navigate, NavLink, Outlet, Route, Routes, useLocation, useOutlet } from 'react-router-dom';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import { AppProvider, useApp } from './context';
import { fa } from './api';
import { Icon, Loading, spring } from './components';
import { HomePage, LoginPage, ProfilePage, GrowthPage, NewPostPage, PostsPage, ChatPage, NotificationsPage, CoachPage, AdminPage, ReportsPage, ForgotPage } from './pages';
import './legacy.css';
import './styles.css';
import './glass.css';

const navigation = [
  { path: '/', label: 'خانهٔ اخوت', icon: 'home' },
  { path: '/posts/', label: 'پست‌ها', icon: 'posts' },
  { path: '/growth/', label: 'رشد فردی', icon: 'growth' },
  { path: '/profile/', label: 'پروفایل من', icon: 'profile' },
];

function Preloader() {
  const { loading, error } = useApp();
  const [progress, setProgress] = useState(0);
  const [visible, setVisible] = useState(true);
  useEffect(() => {
    if (!loading) { setProgress(100); const timer = setTimeout(() => setVisible(false), 180); return () => clearTimeout(timer); }
    const timer = setInterval(() => setProgress(p => Math.min(92, p + (95 - p) / 9)), 100);
    return () => clearInterval(timer);
  }, [loading]);
  return <AnimatePresence>{visible && !error && <motion.div className="react-preloader" exit={{ opacity: 0 }} transition={{ duration: .35 }} role="status" aria-label="در حال بارگذاری اخوت">
    <motion.strong animate={{ color: progress === 100 ? '#E6F2EF' : '#9FB5AF' }} initial={{ color: '#E6F2EF' }} transition={{ duration: .8 }}>اخوت</motion.strong>
    <small dir="ltr">loading... {Math.round(progress)}%</small>
    <div className="preloader-bar" aria-hidden="true"><i style={{ width: Math.round(progress) + '%' }} /></div>
  </motion.div>}</AnimatePresence>;
}

function Guard({ role }: { role?: 'coach' | 'admin' }) {
  const { user, loading, data } = useApp();
  const location = useLocation();
  if (loading) return <Loading />;
  if (!user) return <Navigate to={'/login/?next=' + encodeURIComponent(location.pathname)} replace />;
  if (!data) return <Loading />;
  if ((role === 'coach' && !user.is_coach) || (role === 'admin' && !user.is_admin)) {
    return <div className="card access-page"><h1>دسترسی محدود</h1><p>دسترسی این صفحه برای حساب شما فعال نیست.</p><Link className="btn" to="/">بازگشت به خانه</Link></div>;
  }
  return <Outlet />;
}

const TOUR_STEPS = [
  ['به اخوت خوش آمدی', 'در خانه، برنامه‌های هفته و محتوای کارگروه‌ها را می‌بینی.'],
  ['پست‌ها', 'روایت اعضا را بخوان، نظر بده و پست‌های مورد علاقه‌ات را به مربی پیشنهاد کن.'],
  ['رشد فردی', 'ورزش، مطالعه و مهارتت را ثبت کن. انتشار خلاصه در پست‌ها با انتخاب خودت است.'],
  ['پروفایل من', 'درصد حضور، برنامهٔ ورزشی، کتاب و پیام‌های مربی اینجاست.'],
  ['همراه اخوت', 'برای راهنمایی صفحات و مرور آمار رشد، روی لوگوی همراه اخوت بزن.'],
];

function Tour() {
  const { user } = useApp();
  const reduced = useReducedMotion();
  const [step, setStep] = useState(() => localStorage.getItem('okhovat-tour-complete') ? -1 : 0);
  const active = !!user && step >= 0;
  const finish = () => { localStorage.setItem('okhovat-tour-complete', '1'); setStep(-1); };
  useEffect(() => {
    if (!active) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') finish();
      else if (event.key === 'ArrowLeft') setStep(s => Math.min(TOUR_STEPS.length - 1, s + 1));
      else if (event.key === 'ArrowRight') setStep(s => Math.max(0, s - 1));
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [active]);
  if (!active) return null;
  const last = step === TOUR_STEPS.length - 1;
  return <div className="tour-backdrop"><motion.section className="card tour-card" role="dialog" aria-modal="true" aria-labelledby="tour-title"
    initial={reduced ? false : { opacity: 0, y: 24, scale: 0.94 }} animate={{ opacity: 1, y: 0, scale: 1 }}
    transition={reduced ? { duration: 0 } : spring}>
    <div className="tour-progress" aria-hidden="true">{TOUR_STEPS.map((_, i) => <i key={i} className={i === step ? 'is-active' : i < step ? 'is-done' : ''} />)}</div>
    <small>قدم {fa(step + 1)} از {fa(TOUR_STEPS.length)}</small>
    <h2 id="tour-title">{TOUR_STEPS[step][0]}</h2><p>{TOUR_STEPS[step][1]}</p>
    <div className="tour-actions">
      <button type="button" className="btn full" onClick={() => { if (last) finish(); else setStep(step + 1); }}>{last ? 'شروع کنیم' : 'بعدی'}</button>
      <button type="button" className="tour-skip" onClick={finish}>رد شدن از راهنما</button>
    </div>
  </motion.section></div>;
}

/** Route-level morph transition; disabled when the user prefers reduced motion. */
function PageStage() {
  const location = useLocation();
  const outlet = useOutlet();
  const reduced = useReducedMotion();
  const ease: [number, number, number, number] = [0.22, 1, 0.36, 1];
  return <AnimatePresence mode="wait" initial={false}>
    <motion.div key={location.pathname} className="page-stage"
      initial={reduced ? false : { opacity: 0, y: 18, filter: 'blur(8px)' }}
      animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
      exit={reduced ? undefined : { opacity: 0, y: -12, filter: 'blur(6px)' }}
      transition={reduced ? { duration: 0 } : { duration: 0.42, ease }}>
      {outlet}
    </motion.div>
  </AnimatePresence>;
}

function Layout() {
  const { user, data, error, reports } = useApp();
  const [menu, setMenu] = useState(false);
  const [dark, setDark] = useState(() => localStorage.getItem('theme') === 'dark');
  const reduced = useReducedMotion();
  const location = useLocation();
  useEffect(() => {
    document.body.dataset.theme = dark ? 'dark' : 'light';
    localStorage.setItem('theme', dark ? 'dark' : 'light');
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content', dark ? '#071512' : '#0F5C55');
  }, [dark]);
  useEffect(() => { setMenu(false); window.scrollTo(0, 0); }, [location.pathname]);
  const coachNav = [navigation[0], navigation[1], { path: '/coach/', label: 'پنل نظارتی', icon: 'users' }, navigation[3]];
  const reportNav = reports.length ? [{ path: '/reports/', label: 'گزارش‌ها', icon: 'study' }] : [];
  const entries = [...(user?.is_coach ? coachNav : navigation), ...reportNav];
  const title = [...entries, { path: '/chat/', label: 'همراه اخوت' }, { path: '/login/', label: 'ورود به اخوت' }].find(n => n.path === location.pathname)?.label || 'اخوت';
  const unread = data?.messages.some(m => !m.seen);
  const navLink = (entry: { path: string; label: string; icon: string }, mobile = false) =>
    <NavLink key={entry.path} end to={entry.path} className={({ isActive }) => (mobile ? 'mobileitem' : 'navitem') + (isActive ? ' active has-pill' : '')}>
      {({ isActive }) => <>
        {isActive && <motion.span layoutId={mobile ? 'dock-pill' : 'side-pill'} className="nav-pill" aria-hidden="true"
          transition={reduced ? { duration: 0 } : spring} />}
        <Icon name={entry.icon} /><span>{entry.label}</span>
      </>}
    </NavLink>;
  return <>
    <a className="skip-link" href="#app">پرش به محتوای اصلی</a>
    <aside id="sidebar" aria-label="ناوبری کناری"><Link className="brand" to="/"><img src="/assets/logo-ui.webp" alt="اخوت" /><div><strong>اخوت</strong><small>کنار هم، رو به رشد</small></div></Link>
      <nav className="navs" aria-label="بخش‌های اخوت">{entries.map(e => navLink(e))}{user?.is_admin && navLink({ path: '/admin/reports/', label: 'مدیریت سایت', icon: 'users' })}</nav>
    </aside>
    <div className={'workspace ' + (location.pathname === '/chat/' ? 'chat-workspace' : '')}>
      <header id="header">
        {location.pathname !== '/chat/' && <div className="breadcrumb"><Link to="/">اخوت</Link> <span aria-hidden="true">/</span> {title}</div>}
        <div className="header-actions">
          {location.pathname !== '/chat/' && <><button type="button" className="iconbtn theme-button" aria-label="تغییر حالت روشن و تاریک" aria-pressed={dark} onClick={() => setDark(!dark)}><Icon name={dark ? 'sun' : 'moon'} /></button>
          <Link className="iconbtn bell-button" to="/notifications/" aria-label="اعلان‌ها"><Icon name="bell" />{data?.notifications.length ? <i className="unread-dot" /> : null}</Link></>}
          <Link className="iconbtn profile-header" to={user ? '/profile/' : '/login/'} aria-label={user ? 'پروفایل' : 'ورود'}>{data?.preferences.avatar ? <img src={data.preferences.avatar} alt="" /> : <Icon name="profile" />}{unread && <i className="unread-dot" />}</Link>
        </div>
      </header>
      <main id="app" tabIndex={-1}>{error ? <div className="card access-page"><p role="alert">{error}</p><button type="button" className="btn" onClick={() => window.location.reload()}>تلاش دوباره</button></div> : <PageStage />}</main>
      {location.pathname !== '/chat/' && <footer>اخوت، جایی برای با هم بودن <span><Icon name="support" /><a href="tel:09052893115">۰۹۰۵۲۸۹۳۱۱۵</a></span></footer>}
    </div>
    <nav id="mobileNav" className={user?.is_coach ? 'coach-dock' : ''} aria-label="ناوبری اصلی">
      {user?.is_coach ? coachNav.map(e => navLink(e, true)) : <>
        {navLink(navigation[0], true)}
        <div className={'react-capsule ' + (menu ? 'open' : '')}>
          <motion.button type="button" className="capsule-logo" aria-label="منوی اخوت" aria-expanded={menu}
            whileTap={reduced ? undefined : { scale: 0.9 }} transition={spring} onClick={() => setMenu(!menu)}>
            {menu ? <Icon name="close" /> : <img src="/assets/logo-ui.webp" alt="اخوت" />}
          </motion.button>
          <AnimatePresence>{menu && <>
            <motion.button type="button" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="capsule-overlay" onClick={() => setMenu(false)} aria-label="بستن منو" />
            <motion.div className="react-shortcuts" initial={{ opacity: 0, y: 24, scale: 0.86 }} animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={{ opacity: 0, y: 16, scale: 0.92 }} transition={reduced ? { duration: 0 } : spring}>
              <Link to="/posts/new/"><Icon name="new" /><span>پست جدید</span></Link>
              <Link to="/growth/"><Icon name="growth" /><span>رشد فردی</span></Link>
              <Link to="/reels/"><Icon name="play" /><span>ریلز</span></Link>
            </motion.div></>}</AnimatePresence>
        </div>
        {navLink(navigation[1], true)}
      </>}
    </nav>
    {location.pathname !== '/chat/' && <Link className="assistant" to="/chat/" aria-label="همراه اخوت"><img src="/assets/logo-ui.webp" alt="" /></Link>}
    <Tour />
  </>;
}

function App() {
  return <AppProvider><BrowserRouter><Preloader /><Routes><Route element={<Layout />}>
    <Route index element={<HomePage />} /><Route path="login/" element={<LoginPage />} /><Route path="forgot-password/" element={<ForgotPage />} />
    <Route element={<Guard />}><Route path="posts/" element={<PostsPage />} /><Route path="posts/new/" element={<NewPostPage />} />
      <Route path="growth/" element={<GrowthPage />} /><Route path="profile/" element={<ProfilePage />} /><Route path="chat/" element={<ChatPage />} />
      <Route path="notifications/" element={<NotificationsPage />} /><Route path="reels/" element={<div className="card access-page"><h1>ریلز</h1><p>به‌زودی فعال می‌شود</p></div>} />
      <Route path="reports/" element={<ReportsPage />} />
    </Route>
    <Route element={<Guard role="coach" />}><Route path="coach/" element={<CoachPage />} /></Route>
    <Route element={<Guard role="admin" />}><Route path="admin/reports/" element={<AdminPage />} /></Route>
    <Route path="*" element={<div className="card access-page"><h1>صفحه پیدا نشد</h1><p>صفحه‌ای که دنبالش بودی در اخوت نیست.</p><Link className="btn" to="/">بازگشت به خانه</Link></div>} />
  </Route></Routes></BrowserRouter></AppProvider>;
}
createRoot(document.getElementById('root')!).render(<React.StrictMode><App /></React.StrictMode>);
