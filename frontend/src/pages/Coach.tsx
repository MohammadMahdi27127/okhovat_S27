import { useEffect, useState, useRef } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { motion, useReducedMotion } from 'framer-motion';
import { api, dateLabel, fa, today, upload, Post, Growth, Form, User, Indicator, IndicatorAnswer } from '../api';
import { useApp } from '../context';
import { Avatar, AvatarUpload, Field, FilePicker, Icon, Loading, Modal, PlanDialog, Reveal, SubmitForm, Title, JalaliDatePicker } from '../components';

type RankingRow = {
  code: string; name: string; ring: string; group: string; value: number | null;
  sport: number | null; study: number | null; reading: number | null;
  attendance: number | null; activity: number | null;
};
type CompareField = 'sport' | 'study' | 'reading' | 'attendance' | 'activity';
const COMPARE_FIELDS: { value: CompareField; label: string; unit: string }[] = [
  { value: 'sport', label: 'ورزش', unit: 'ساعت' },
  { value: 'study', label: 'درس', unit: 'ساعت' },
  { value: 'reading', label: 'مطالعه', unit: 'صفحه' },
  { value: 'attendance', label: 'حضور', unit: '٪' },
  { value: 'activity', label: 'فعالیت در سایت', unit: 'پست' },
];
type TrackingParameter = { value: string; label: string };
type TrackingStudent = {
  code: string; name: string; ring: string; team: string; parameters: string[];
  tracking_active: boolean; latest_submission: string | null; sync_status: string | null;
};
type TrackingStudents = {
  students: TrackingStudent[]; parameters: TrackingParameter[]; google_sheet_url: string | null;
};
type TrackingConfig = {
  parameters: string[]; indicators: Indicator[]; active: boolean;
};

const INDICATOR_TYPES: { value: string; label: string }[] = [
  { value: 'checkbox', label: 'چک‌باکس (بله/خیر)' },
  { value: 'text', label: 'ورودی متن' },
  { value: 'number', label: 'ورودی عدد' },
  { value: 'radio', label: 'رادیو باتن (چندگزینه‌ای)' },
  { value: 'textarea', label: 'متن بلند' },
];

function makeIndicator(): Indicator {
  return {
    id: 'ci_' + Math.random().toString(36).slice(2, 10),
    label: '', type: 'checkbox', options: [], unit: '', required: false,
  };
}

function splitOptions(text: string): string[] {
  return text.split(/[،,\n]/).map(item => item.trim()).filter(Boolean).slice(0, 20);
}

function indicatorAnswer(row: IndicatorAnswer): string {
  if (row.type === 'checkbox') return row.value ? 'بله' : 'خیر';
  if (row.value === null || row.value === '') return '—';
  return String(row.value);
}

function SpecialTracking() {
  const [search, setSearch] = useState('');
  const [result, setResult] = useState<TrackingStudents | null>(null);
  const [selected, setSelected] = useState<TrackingStudent[]>([]);
  const [editing, setEditing] = useState<TrackingStudent | null>(null);
  const [parameters, setParameters] = useState<string[]>([]);
  const [indicators, setIndicators] = useState<Indicator[]>([]);
  const [active, setActive] = useState(true);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [reload, setReload] = useState(0);

  useEffect(() => {
    let current = true;
    const timer = setTimeout(() => {
      setLoading(true); setError('');
      api<TrackingStudents>('coach/tracking/students/?search=' + encodeURIComponent(search.trim()))
        .then(value => { if (current) setResult(value); })
        .catch(reason => { if (current) setError((reason as Error).message); })
        .finally(() => { if (current) setLoading(false); });
    }, 180);
    return () => { current = false; clearTimeout(timer); };
  }, [search, reload]);

  function addStudent(student: TrackingStudent) {
    setSelected(current => current.some(item => item.code === student.code)
      ? current : [...current, student]);
  }
  function updateStudent(student: TrackingStudent) {
    setSelected(current => current.map(item => item.code === student.code ? student : item));
  }
  async function openEditor(student: TrackingStudent) {
    setError(''); setNotice('');
    try {
      const config = await api<TrackingConfig>(
        'coach/tracking/students/' + student.code + '/'
      );
      setParameters(Array.isArray(config.parameters) ? config.parameters : []);
      setIndicators(Array.isArray(config.indicators) ? config.indicators : []);
      setActive(Boolean(config.active)); setEditing(student);
    } catch (reason) { setError((reason as Error).message); }
  }
  function updateIndicator(id: string, patch: Partial<Indicator>) {
    setIndicators(current => current.map(item => item.id === id ? { ...item, ...patch } : item));
  }
  function cleanIndicators(): Indicator[] | null {
    for (const item of indicators) {
      if (!item.label.trim()) { setError('عنوان همهٔ شاخص‌های سفارشی را وارد کنید.'); return null; }
      if (item.type === 'radio' && !item.options.length) {
        setError('برای رادیو باتن حداقل یک گزینه لازم است.'); return null;
      }
    }
    return indicators.map(item => ({
      ...item, label: item.label.trim(),
      options: item.type === 'radio' ? item.options : [],
      unit: item.type === 'number' ? item.unit.trim() : '',
    }));
  }
  async function saveConfig() {
    if (!editing || busy) return;
    setError(''); setNotice('');
    const cleaned = cleanIndicators();
    if (!cleaned) return;
    setBusy(true);
    try {
      const saved = await api<TrackingConfig>(
        'coach/tracking/students/' + editing.code + '/', 'PUT',
        { parameters, indicators: cleaned, active },
      );
      updateStudent({ ...editing, parameters: saved.parameters, tracking_active: saved.active });
      setEditing(null); setNotice('تنظیم پیگیری ذخیره شد. فرم رشد عضو از این پس همین شاخص‌ها را مشخص می‌کند.');
      setReload(value => value + 1);
    } catch (reason) { setError((reason as Error).message); }
    finally { setBusy(false); }
  }
  async function retry(student: TrackingStudent) {
    try {
      await api('coach/tracking/students/' + student.code + '/retry/', 'POST', {});
      setNotice('ارسال دوباره در صف قرار گرفت.'); setReload(value => value + 1);
    } catch (reason) { setError((reason as Error).message); }
  }
  const labels = Object.fromEntries((result?.parameters || []).map(item => [item.value, item.label]));

  return <>
    <p className="muted tracking-intro">شاخص‌های رشد را برای هر عضو به‌صورت مستقل مشخص کنید. گزارش پیگیری همهٔ اعضا در صفحه‌گستردهٔ مشترک نوشته می‌شود.</p>
    <Reveal className="card tracking-search">
      <label className="field">جست‌وجوی عضو
        <input aria-label="جست‌وجوی عضو" value={search}
          onChange={event => setSearch(event.target.value)} placeholder="نام یا کد گروهی" />
      </label>
      {result?.google_sheet_url && <a className="btn soft" href={result.google_sheet_url}
        target="_blank" rel="noopener noreferrer">مشاهده گزارش در Google Sheets</a>}
      {!result?.google_sheet_url && <p className="muted">گزارش Sheets هنوز توسط مدیر پیکربندی نشده است.</p>}
    </Reveal>
    {error && <p className="login-error" role="alert">{error}</p>}
    {notice && <p className="saved-note" role="status">{notice}</p>}
    <Reveal className="card">
      <div className="sectionhead"><h2>همهٔ اعضای فعال</h2><span className="badge">{fa(result?.students.length || 0)} عضو</span></div>
      {loading ? <Loading /> : result?.students.length ? <div className="tracking-student-list">
        {result.students.map(student => <article className="tracking-student" key={student.code}>
          <div className="tracking-student-info">
            <strong>{student.name}</strong><small>{student.code} · {student.ring || student.team || 'بدون گروه'}</small>
            <span className={student.tracking_active ? 'badge' : 'muted'}>
              {student.tracking_active
                ? (student.parameters.map(parameter => labels[parameter] || parameter).join('، ') || 'بدون شاخص')
                : 'پیگیری غیرفعال'}
            </span>
            <small>آخرین گزارش: {student.latest_submission
              ? dateLabel(student.latest_submission + 'T12:00:00') : 'ثبت نشده'} · همگام‌سازی: {student.sync_status || 'در انتظار گزارش'}</small>
          </div>
          <div className="tracking-actions">
            <button className="btn soft" onClick={() => addStudent(student)}
              disabled={selected.some(item => item.code === student.code)}>
              {selected.some(item => item.code === student.code) ? 'انتخاب شده' : 'افزودن به انتخاب'}
            </button>
            <button className="btn" onClick={() => openEditor(student)}>تنظیم شاخص‌ها</button>
            {(student.sync_status === 'failed' || student.sync_status === 'retry') &&
              <button className="btn soft" onClick={() => retry(student)}>تلاش دوباره برای Sheets</button>}
          </div>
        </article>)}
      </div> : <p className="muted">عضوی با این مشخصات پیدا نشد.</p>}
    </Reveal>
    <Reveal className="card">
      <div className="sectionhead"><h2>اعضای انتخاب‌شده</h2><span className="badge">{fa(selected.length)}</span></div>
      {selected.length ? <div className="tracking-selected-list">{selected.map(student => <article key={student.code}>
        <div><strong>{student.name}</strong><small>{student.parameters.map(parameter => labels[parameter] || parameter).join('، ') || 'هنوز پیکربندی نشده'}</small></div>
        <button className="btn soft" onClick={() => openEditor(student)}>تنظیم پیگیری</button>
        <button className="link" aria-label={'حذف ' + student.name + ' از انتخاب'}
          onClick={() => setSelected(current => current.filter(item => item.code !== student.code))}>حذف</button>
      </article>)}</div> : <p className="muted">برای تنظیم فردی، عضو یا اعضا را از فهرست بالا انتخاب کنید.</p>}
    </Reveal>
    {editing && <Modal title={'تنظیم پیگیری · ' + editing.name} close={() => setEditing(null)}>
      <p className="muted">این انتخاب فقط برای همین عضو ذخیره می‌شود. می‌توانید از شاخص‌های آمادهٔ فرم رشد انتخاب کنید یا شاخص سفارشی بسازید.</p>
      <div className="tracking-options">{(result?.parameters || []).map(option =>
        <label className="check" key={option.value}>
          <input type="checkbox" checked={parameters.includes(option.value)}
            onChange={event => setParameters(current => event.target.checked
              ? [...current, option.value] : current.filter(item => item !== option.value))} />
          <span>{option.label}</span>
        </label>)}</div>
      <div className="indicator-builder">
        <div className="sectionhead">
          <h3>شاخص‌های سفارشی</h3>
          <button type="button" className="btn soft" onClick={() => setIndicators(current => [...current, makeIndicator()])}>افزودن شاخص</button>
        </div>
        {indicators.length ? indicators.map(item => <article className="indicator-row" key={item.id}>
          <label className="field"><span>عنوان شاخص</span>
            <input aria-label="عنوان شاخص سفارشی" value={item.label} maxLength={80}
              onChange={event => updateIndicator(item.id, { label: event.target.value })}
              placeholder="مثلاً: نمرهٔ آزمون هفته" /></label>
          <label className="field"><span>نوع فیلد</span>
            <select aria-label="نوع فیلد شاخص" value={item.type}
              onChange={event => updateIndicator(item.id, {
                type: event.target.value,
                options: event.target.value === 'radio' ? item.options : [],
              })}>
              {INDICATOR_TYPES.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}</select></label>
          {item.type === 'radio' && <label className="field"><span>گزینه‌ها (با «،» جدا کنید)</span>
            <input aria-label="گزینه‌های شاخص" value={item.options.join('، ')} maxLength={300}
              onChange={event => updateIndicator(item.id, { options: splitOptions(event.target.value) })}
              placeholder="عالی، خوب، متوسط، ضعیف" /></label>}
          {item.type === 'number' && <label className="field"><span>یکا (اختیاری)</span>
            <input aria-label="یکای شاخص" value={item.unit} maxLength={20}
              onChange={event => updateIndicator(item.id, { unit: event.target.value })} placeholder="مثلاً: صفحه" /></label>}
          <div className="indicator-row-actions">
            <label className="check"><input type="checkbox" checked={item.required}
              onChange={event => updateIndicator(item.id, { required: event.target.checked })} /><span>پاسخ اجباری</span></label>
            <button type="button" className="link" aria-label={'حذف شاخص ' + (item.label || item.id)}
              onClick={() => setIndicators(current => current.filter(row => row.id !== item.id))}>حذف</button>
          </div>
        </article>) : <p className="muted">هنوز شاخص سفارشی نساخته‌اید.</p>}
      </div>
      <label className="check tracking-active"><input type="checkbox" checked={active}
        onChange={event => setActive(event.target.checked)} /><span>پیگیری این عضو فعال باشد</span></label>
      {error && <p className="login-error" role="alert">{error}</p>}
      <button className="btn full" disabled={busy || (active && !parameters.length && !indicators.length)}
        onClick={saveConfig}>{busy ? 'در حال ذخیره…' : 'ذخیرهٔ تنظیمات'}</button>
    </Modal>}
  </>;
}

function ComparePeople() {
  const { data } = useApp();
  const directory = data?.directory || [];
  const [search, setSearch] = useState('');
  const [codes, setCodes] = useState<string[]>([]);
  const [fields, setFields] = useState<CompareField[]>(['sport', 'study', 'reading']);
  const [rows, setRows] = useState<RankingRow[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [since, setSince] = useState(() => {
    const d = new Date(); d.setDate(d.getDate() - 6);
    return d.toISOString().slice(0, 10);
  });
  const [until, setUntil] = useState(today());

  function applyPreset(days: number) {
    const d = new Date(); d.setDate(d.getDate() - (days - 1));
    setSince(d.toISOString().slice(0, 10));
    setUntil(today());
  }

  useEffect(() => {
    if (!codes.length) { setRows([]); return; }
    let active = true;
    setLoading(true); setError('');
    const params = new URLSearchParams();
    codes.forEach(c => params.append('codes', c));
    if (since) params.set('since', since);
    if (until) params.set('until', until);
    api<{ rows: RankingRow[]; since: string; until: string }>('coach/compare/?' + params.toString())
      .then(result => { if (active) setRows(result.rows); })
      .catch(reason => { if (active) setError((reason as Error).message); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [codes, since, until]);

  const filtered = directory.filter(p => (p.name + p.code).includes(search) && !codes.includes(p.code));
  function add(code: string) { setCodes(current => [...current, code]); setSearch(''); }
  function remove(code: string) { setCodes(current => current.filter(c => c !== code)); }
  function toggleField(field: CompareField) {
    setFields(current => current.includes(field)
      ? current.filter(f => f !== field) : [...current, field]);
  }

  const rowMap = new Map(rows.map(r => [r.code, r]));
  const selected = codes.map(code => rowMap.get(code) || { code, name: code, ring: '', group: '', value: null, sport: null, study: null, reading: null, attendance: null, activity: null });
  const best = (field: CompareField) => {
    const values = selected.map(r => r[field]).filter((v): v is number => v !== null);
    return values.length ? Math.max(...values) : null;
  };

  return <>
    <p className="muted tracking-intro">افراد مورد نظر را انتخاب کنید تا شاخص‌های رشد آن‌ها در بازهٔ زمانی مشخص‌شده کنار هم مقایسه شوند.</p>
    <Reveal className="card">
      <div className="sectionhead"><h2>بازهٔ زمانی</h2></div>
      <div className="compare-dates">
        <JalaliDatePicker label="از" value={since} onChange={setSince} max={until} />
        <JalaliDatePicker label="تا" value={until} onChange={setUntil} min={since} max={today()} />
        <div className="compare-presets">
          <button type="button" className="btn soft" onClick={() => applyPreset(7)}>۷ روز</button>
          <button type="button" className="btn soft" onClick={() => applyPreset(30)}>۳۰ روز</button>
          <button type="button" className="btn soft" onClick={() => applyPreset(90)}>۳ ماه</button>
          <button type="button" className="btn soft" onClick={() => applyPreset(180)}>۶ ماه</button>
        </div>
      </div>
    </Reveal>
    <Reveal className="card">
      <div className="sectionhead"><h2>انتخاب افراد</h2><span className="badge">{fa(codes.length)} نفر</span></div>
      <div className="compare-picker">
        <label className="field">جست‌وجوی عضو
          <input aria-label="جست‌وجوی عضو برای مقایسه" value={search}
            onChange={e => setSearch(e.target.value)} placeholder="نام یا کد گروهی" />
        </label>
        {search && filtered.length ? <div className="compare-suggestions">
          {filtered.slice(0, 8).map(p => <button key={p.code} className="compare-suggestion" onClick={() => add(p.code)}>
            <strong>{p.name}</strong><small>{p.code}{p.ring ? ' · ' + p.ring : ''}</small>
          </button>)}
        </div> : search ? <p className="muted">عضوی با این مشخصات پیدا نشد.</p> : null}
      </div>
      {codes.length ? <div className="compare-chips">
        {codes.map(code => {
          const person = directory.find(p => p.code === code);
          return <span className="compare-chip" key={code}>
            <span>{person?.name || code}</span>
            <button aria-label={'حذف ' + (person?.name || code)} onClick={() => remove(code)}>×</button>
          </span>;
        })}
      </div> : <p className="muted">حداقل دو نفر را برای مقایسه انتخاب کنید.</p>}
    </Reveal>

    {codes.length >= 2 && <>
      <Reveal className="card">
        <h2>شاخص‌های مقایسه</h2>
        <div className="tracking-options">
          {COMPARE_FIELDS.map(f => <label className="check" key={f.value}>
            <input type="checkbox" checked={fields.includes(f.value)} onChange={() => toggleField(f.value)} />
            <span>{f.label}</span>
          </label>)}
        </div>
      </Reveal>
      <Reveal className="card">
        <div className="sectionhead"><h2>جدول مقایسه</h2>
          <span className="muted" style={{ fontSize: 12 }}>{dateLabel(since + 'T12:00:00')} تا {dateLabel(until + 'T12:00:00')}</span>
        </div>
        {error && <p className="login-error" role="alert">{error}</p>}
        {loading ? <Loading /> : fields.length ? <div className="compare-table-wrap"><table className="compare-table">
          <thead><tr><th>شاخص</th>{selected.map(r => <th key={r.code}>{r.name}</th>)}</tr></thead>
          <tbody>{fields.map(field => {
            const fieldInfo = COMPARE_FIELDS.find(f => f.value === field)!;
            const top = best(field);
            return <tr key={field}><th>{fieldInfo.label}</th>
              {selected.map(r => {
                const v = r[field];
                const isBest = v !== null && top !== null && v === top && top > 0;
                return <td key={r.code} className={isBest ? 'compare-best' : ''}>
                  {v === null ? <span className="muted">—</span> : <><b>{fa(Number(v.toFixed(1)))}</b><small>{fieldInfo.unit}</small></>}
                </td>;
              })}
            </tr>;
          })}</tbody>
        </table></div> : <p className="muted">حداقل یک شاخص را انتخاب کنید.</p>}
      </Reveal>
    </>}
  </>;
}

export function CoachPage() {
  const { data, refresh, toast } = useApp();
  const [tab, setTab] = useState('personal');
  const [person, setPerson] = useState('');
  const [search, setSearch] = useState('');
  const [metric, setMetric] = useState('sport');
  const [by, setBy] = useState('person');
  const [scope, setScope] = useState('all');
  const [team, setTeam] = useState('');
  const [rows, setRows] = useState<RankingRow[]>([]);
  const [programs, setPrograms] = useState<Post[]>([]);
  const [reports, setReports] = useState<Growth[]>([]);
  const [programKind, setProgramKind] = useState('کارگروه');
  const [programTarget, setProgramTarget] = useState('');
  const [program, setProgram] = useState('');
  const [busy, setBusy] = useState(false);
  const [audience, setAudience] = useState('all');
  const [error, setError] = useState('');
  const directory = data?.directory || [];
  const teams = [...new Set(directory.map(p => p.team))].filter(Boolean);
  const rings = [...new Set(directory.map(p => p.ring))].filter(Boolean);
  useEffect(() => {
    let active = true;
    setBusy(true); setError('');
    api<{ rows: RankingRow[]; programs: Post[]; reports: Growth[] }>('oversight/?' + new URLSearchParams({ metric, team: scope === 'group' ? team : '', person: tab === 'personal' ? person : '' }))
      .then(result => { if (active) { setRows(result.rows); setPrograms(result.programs); setReports(result.reports); } })
      .catch(e => { if (active) setError(e.message); }).finally(() => { if (active) setBusy(false); });
    return () => { active = false; };
  }, [metric, scope, team, person, tab]);
  const metrics: Record<string, string> = { sport: 'ورزش', reading: 'مطالعه', attendance: 'حضور', activity: 'فعالیت در سایت' };
  let ranking = rows;
  if (by !== 'person') {
    const grouped = new Map<string, { total: number; count: number }>();
    rows.forEach(row => {
      const name = by === 'ring' ? row.ring : row.group;
      if (!name) return;
      const item = grouped.get(name) || { total: 0, count: 0 };
      if (row.value !== null) { item.total += row.value; item.count++; }
      grouped.set(name, item);
    });
    ranking = [...grouped].map(([name, value]) => ({ code: name, name, ring: '', group: '', value: value.count ? metric === 'attendance' ? value.total / value.count : value.total : null, sport: null, study: null, reading: null, attendance: null, activity: null }));
  }
  ranking = [...ranking].sort((a, b) => (b.value ?? -1) - (a.value ?? -1));
  if (scope === 'top') ranking = ranking.slice(0, 10);
  if (scope === 'bottom') ranking = ranking.slice(-10).reverse();
  const max = Math.max(1, ...ranking.map(r => r.value || 0));
  const selectedProgram = programs.find(p => p.id === program);
  const audienceOptions = audience === 'person' ? directory.map(p => [p.code, p.name]) : (audience === 'ring' ? rings : teams).map(n => [n, n]);
  return <>
    <Title title="پنل نظارتی" subtitle="مرور مسیر رشد اعضا و گروه‌ها" />
    <div className="tabs"><button className={'tab ' + (tab === 'personal' ? 'active' : '')} onClick={() => setTab('personal')}>نظارت فردی</button><button className={'tab ' + (tab === 'collective' ? 'active' : '')} onClick={() => setTab('collective')}>نظارت جمعی</button><button className={'tab ' + (tab === 'compare' ? 'active' : '')} onClick={() => setTab('compare')}>مقایسه افراد</button><button className={'tab ' + (tab === 'special' ? 'active' : '')} onClick={() => setTab('special')}>پیگیری افراد خاص</button></div>
    {error && <p className="login-error" role="alert">{error}</p>}
    {tab === 'special' ? <SpecialTracking /> : tab === 'compare' ? <ComparePeople /> : tab === 'personal' ? <>
      <Reveal className="card"><label className="field">جست‌وجوی عضو<input value={search} onChange={e => setSearch(e.target.value)} placeholder="نام یا کد گروهی" /></label>
        <label className="field">انتخاب عضو<select value={person} onChange={e => setPerson(e.target.value)}><option value="">انتخاب کنید</option>{directory.filter(p => (p.name + p.code).includes(search)).map(p => <option value={p.code} key={p.code}>{p.name}</option>)}</select></label>
        <h2>رشد فردی در هفت روز اخیر</h2>
        {reports.length ? reports.map(g => <article className="coach-record" key={g.day}><b>{dateLabel(g.day + 'T12:00:00')}</b><p>{fa(g.sport)} ساعت ورزش · {fa(g.study || 0)} ساعت درس · {fa(g.reading)} صفحه مطالعه</p>
          {g.skillTitle && <h3>{g.skillTitle}</h3>}{[g.learned, g.practice, g.responsibility, g.leisure].filter(Boolean).map((text, i) => <p key={i}>{text}</p>)}{!!g.indicators?.length && <dl className="coach-indicators">{g.indicators.map(row => <div key={row.id}><dt>{row.label}</dt><dd>{indicatorAnswer(row)}</dd></div>)}</dl>}{g.proof && <a className="link" href={g.proof}>دریافت مستندات</a>}</article>) : <p>{person ? 'گزارشی در این بازه ثبت نشده است.' : 'یک عضو انتخاب کنید.'}</p>}
      </Reveal>
      <Reveal className="card"><h2>جلسات کارگروه و برنامه‌های حلقه</h2><label className="field">نوع<select value={programKind} onChange={e => { setProgramKind(e.target.value); setProgramTarget(''); setProgram(''); }}><option>کارگروه</option><option>حلقه</option></select></label>
        <label className="field">انتخاب گروه<select value={programTarget} onChange={e => { setProgramTarget(e.target.value); setProgram(''); }}><option value="">انتخاب کنید</option>{(programKind === 'حلقه' ? rings : teams).map(n => <option key={n}>{n}</option>)}</select></label>
        <label className="field">انتخاب برنامه<select value={program} onChange={e => setProgram(e.target.value)}><option value="">انتخاب کنید</option>{programs.filter(p => p.type === programKind && (programKind === 'حلقه' ? p.ring : p.group) === programTarget).map(p => <option key={p.id} value={p.id}>{p.title}</option>)}</select></label>
        {selectedProgram && <article><h3>{selectedProgram.title}</h3><p>{selectedProgram.text}</p>{selectedProgram.image && <img className="feed-media" src={selectedProgram.image} alt="" />}</article>}
      </Reveal>
    </> : <>
      <Reveal className="card coach-controls">
        <label className="field">شاخص<select value={metric} onChange={e => setMetric(e.target.value)}>{Object.entries(metrics).map(([value, text]) => <option key={value} value={value}>{text}</option>)}</select></label>
        <label className="field">رده‌بندی<select value={by} onChange={e => setBy(e.target.value)}><option value="person">افراد</option><option value="ring">حلقه‌ها</option><option value="group">کارگروه‌ها</option></select></label>
        <label className="field">نمایش<select value={scope} onChange={e => setScope(e.target.value)}><option value="all">اعضای کل</option><option value="group">بر اساس کارگروه</option><option value="top">ده نفر اول</option><option value="bottom">ده نفر آخر</option></select></label>
        {scope === 'group' && <label className="field">کارگروه<select value={team} onChange={e => setTeam(e.target.value)}><option value="">همه</option>{teams.map(n => <option key={n}>{n}</option>)}</select></label>}
      </Reveal>
      <Reveal className="card"><h2>{metrics[metric]}</h2>{busy ? <Loading /> : <>
        <div className="coach-chart" aria-hidden="true">{ranking.map(row => <div key={row.code}><small>{row.value === null ? '—' : fa(row.value)}</small><i style={{ height: 108 * (row.value || 0) / max }} /><span>{row.name}</span></div>)}</div>
        <ol className="coach-ranking">{ranking.map(row => <li key={row.code}><span>{row.name}</span><b>{row.value === null ? 'ثبت نشده' : fa(row.value)}</b></li>)}</ol>
      </>}</Reveal>
      <Reveal className="card"><h2>پیام دربارهٔ رشد فردی</h2><SubmitForm label="ارسال پیام" onSubmit={async f => {
        await api('messages/', 'POST', { scope: audience, target: f.get('target') || '', text: f.get('text') }); await refresh(); toast('پیام ارسال شد');
      }}><label className="field">مخاطب<select value={audience} onChange={e => setAudience(e.target.value)}><option value="all">همهٔ اعضا</option><option value="group">اعضای کارگروه</option><option value="ring">اعضای حلقه</option><option value="person">یک فرد</option></select></label>
        {audience !== 'all' && <label className="field">انتخاب مخاطب<select name="target" required key={audience}><option value="">انتخاب کنید</option>{audienceOptions.map(([value, name]) => <option key={value} value={value}>{name}</option>)}</select></label>}
        <Field name="text" label="متن پیام" type="textarea" required maxLength={4000} />
      </SubmitForm><h3>آرشیو پیام‌های ارسال‌شده</h3>{data?.archive.map(message => <article className="coach-record" key={message.id}><b>{message.label}</b><p>{message.body}</p><small>{dateLabel(message.created)}</small></article>)}</Reveal>
    </>}
  </>;
}
