import { FormEvent, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { api, fa, Post, User } from '../api';
import { useApp } from '../context';
import { Field, Icon, Loading, Modal, Reveal, SubmitForm, Title } from '../components';

type Weekly = { members: { code: string; name: string; nights: number }[]; rings: { actor__ring: string; count: number }[]; groups: { actor__team: string; count: number }[] };
type Assignment = { id: string; responsibility: string; label: string; group: string; user: string; name: string };
type ManagerData = { managers: Assignment[]; responsibilities: { value: string; label: string }[] };
type CoachStudent = { id: string; coach: string; coach_name: string; student: string; student_name: string };
type CoachSheet = { coach: string; coach_name: string; spreadsheet_id: string };

function ReportManagers() {
  const { toast } = useApp();
  const [data, setData] = useState<ManagerData | null>(null);
  const [error, setError] = useState('');
  const load = () => api<ManagerData>('admin/report-managers/').then(setData).catch(e => setError(e.message));
  useEffect(() => { load(); }, []);
  async function remove(id: string) {
    try { await api('admin/report-managers/' + id + '/', 'DELETE'); await load(); toast('مسئول گزارش حذف شد'); }
    catch (e) { setError((e as Error).message); }
  }
  const managers = data?.managers ?? [];
  const responsibilities = data?.responsibilities ?? [];
  return <Reveal className="card"><h2>مسئولان گزارش گروهی</h2>
    <p className="muted">برای هر گروه و هر مسئولیت، یک عضو را به عنوان مسئول گزارش تعیین کنید. فقط همین افراد به گزارش آن گروه دسترسی دارند.</p>
    {error && <p className="login-error" role="alert">{error}</p>}
    {managers.map(item => <div className="rank" key={item.id}>
      <span>{item.label} · گروه {item.group} · {item.name} ({item.user})</span>
      <button className="btn soft" onClick={() => remove(item.id)}>حذف</button>
    </div>)}
    {data && !managers.length && <p className="muted">هنوز مسئولی تعیین نشده است.</p>}
    {data && <SubmitForm label="ذخیرهٔ مسئول گزارش" onSubmit={async f => {
      await api('admin/report-managers/', 'POST', { responsibility: f.get('responsibility'), group: f.get('group'), code: f.get('code') });
      await load(); toast('مسئول گزارش ذخیره شد');
    }}>
      <label className="field"><span>مسئولیت</span>
        <select name="responsibility" required defaultValue="">
          <option value="" disabled>انتخاب مسئولیت</option>
          {responsibilities.map(item => <option key={item.value} value={item.value}>{item.label}</option>)}
        </select>
      </label>
      <Field label="گروه (حلقه)" name="group" required />
      <Field label="کد گروهی مسئول" name="code" required />
    </SubmitForm>}
  </Reveal>;
}

function CoachTrackingAccess() {
  const { data, toast } = useApp();
  const [assignments, setAssignments] = useState<CoachStudent[]>([]);
  const [sheets, setSheets] = useState<CoachSheet[]>([]);
  const [error, setError] = useState('');
  async function load() {
    try {
      const [assignmentData, sheetData] = await Promise.all([
        api<{ assignments: CoachStudent[] }>('admin/coach-students/'),
        api<{ sheets: CoachSheet[] }>('admin/coach-sheets/'),
      ]);
      setAssignments(assignmentData.assignments || []);
      setSheets(sheetData.sheets || []);
      setError('');
    } catch (e) { setError((e as Error).message); }
  }
  useEffect(() => { load(); }, []);
  const coaches = data?.directory.filter(person => person.is_coach) || [];
  const students = data?.directory.filter(person => !person.is_coach && !person.is_admin) || [];
  async function removeAssignment(id: string) {
    try { await api('admin/coach-students/' + id + '/', 'DELETE'); await load(); toast('دسترسی پیگیری غیرفعال شد'); }
    catch (e) { setError((e as Error).message); }
  }
  async function removeSheet(code: string) {
    try { await api('admin/coach-sheets/' + code + '/', 'DELETE'); await load(); toast('گزارش مربی جدا شد'); }
    catch (e) { setError((e as Error).message); }
  }
  return <Reveal className="card tracking-admin">
    <h2>پیگیری افراد خاص · دسترسی مربیان</h2>
    <p className="muted">هر عضو فقط به یک مربی اختصاص داده می‌شود. برای حفظ حریم خصوصی، هر مربی باید صفحه‌گستردهٔ جداگانه داشته باشد.</p>
    {error && <p className="login-error" role="alert">{error}</p>}
    <h3>اختصاص عضو به مربی</h3>
    <SubmitForm label="ثبت دسترسی" onSubmit={async form => {
      await api('admin/coach-students/', 'POST', { coach: form.get('coach'), student: form.get('student') });
      await load(); toast('دسترسی مربی به عضو ثبت شد');
    }}>
      <label className="field"><span>مربی</span><select name="coach" required defaultValue="">
        <option value="" disabled>انتخاب مربی</option>
        {coaches.map(person => <option key={person.code} value={person.code}>{person.name} · {person.code}</option>)}
      </select></label>
      <label className="field"><span>عضو</span><select name="student" required defaultValue="">
        <option value="" disabled>انتخاب عضو</option>
        {students.map(person => <option key={person.code} value={person.code}>{person.name} · {person.code}</option>)}
      </select></label>
    </SubmitForm>
    <div className="tracking-admin-list">{assignments.map(item => <div className="tracking-admin-row" key={item.id}>
      <span>{item.student_name} · {item.student} <small>مربی: {item.coach_name}</small></span>
      <button className="btn soft" onClick={() => removeAssignment(item.id)}>غیرفعال‌سازی</button>
    </div>)}</div>
    <h3>صفحه‌گستردهٔ خصوصی مربی</h3>
    <p className="muted">شناسه را از نشانی بین ‎/d/‎ و ‎/edit‎ بردارید. سرویس فقط در همان صفحه‌گستردهٔ تعیین‌شده می‌نویسد.</p>
    <SubmitForm label="ذخیرهٔ صفحه‌گسترده" onSubmit={async form => {
      await api('admin/coach-sheets/', 'POST', {
        coach: form.get('coach'), spreadsheet_id: form.get('spreadsheet_id'),
      });
      await load(); toast('صفحه‌گستردهٔ مربی ثبت شد');
    }}>
      <label className="field"><span>مربی</span><select name="coach" required defaultValue="">
        <option value="" disabled>انتخاب مربی</option>
        {coaches.map(person => <option key={person.code} value={person.code}>{person.name} · {person.code}</option>)}
      </select></label>
      <Field label="شناسهٔ صفحه‌گسترده" name="spreadsheet_id" required maxLength={200} />
    </SubmitForm>
    <div className="tracking-admin-list">{sheets.map(item => <div className="tracking-admin-row" key={item.coach}>
      <span>{item.coach_name} · {item.coach}<small>{item.spreadsheet_id}</small></span>
      <button className="btn soft" onClick={() => removeSheet(item.coach)}>حذف اتصال</button>
    </div>)}</div>
  </Reveal>;
}

function PasswordResetDialog({ member, close }: { member: User; close: () => void }) {
  const { toast } = useApp();
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [done, setDone] = useState('');

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    if (password.length < 10) { setError('رمز جدید باید حداقل ۱۰ نویسه باشد.'); return; }
    if (/^[0-9]+$/.test(password)) { setError('رمز جدید نباید فقط عدد باشد.'); return; }
    if (password !== confirm) { setError('تکرار رمز با رمز جدید یکسان نیست.'); return; }
    setBusy(true); setError(''); setDone('');
    try {
      const result = await api<{ sessions_revoked: number }>('admin/members/' + member.code + '/password/', 'POST', { password });
      setPassword(''); setConfirm('');
      setDone('رمز «' + member.name + '» تغییر کرد' +
        (result.sessions_revoked ? ' و ' + fa(result.sessions_revoked) + ' نشست قبلی بسته شد.' : '.'));
      toast('رمز عبور تغییر کرد');
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  return <Modal title={'تغییر رمز ' + member.name} close={close}>
    <p className="muted">رمز فعلی قابل مشاهده نیست؛ فقط رمز جدید تعیین می‌شود. با ذخیره، نشست‌های قبلی این کاربر بسته می‌شوند.</p>
    <form onSubmit={submit}>
      <label className="field"><span>رمز جدید</span>
        <input name="new-password" type={show ? 'text' : 'password'} value={password} onChange={e => setPassword(e.target.value)}
          required minLength={10} maxLength={256} autoComplete="new-password" aria-describedby="password-help" />
      </label>
      <label className="field"><span>تکرار رمز جدید</span>
        <input name="confirm-password" type={show ? 'text' : 'password'} value={confirm} onChange={e => setConfirm(e.target.value)}
          required minLength={10} maxLength={256} autoComplete="new-password" />
      </label>
      <button type="button" className="link password-visibility" aria-pressed={show} onClick={() => setShow(!show)}>
        <Icon name={show ? 'eyeOff' : 'eye'} />{show ? 'پنهان کردن رمز' : 'نمایش رمز'}
      </button>
      <small id="password-help" className="muted">حداقل ۱۰ نویسه، غیرعددی و متفاوت از کد گروهی و نام کاربر.</small>
      {error && <p className="login-error" role="alert">{error}</p>}
      {done && <p className="saved-note" role="status">{done}</p>}
      <button className="btn full" type="submit" disabled={busy}>{busy ? 'در حال ذخیره…' : 'ذخیرهٔ رمز جدید'}</button>
    </form>
  </Modal>;
}

export function AdminPage() {
  const { data, refresh, toast, restore } = useApp();
  const [editing, setEditing] = useState<User | null>(null);
  const [passwordFor, setPasswordFor] = useState<User | null>(null);
  const [report, setReport] = useState<Weekly | null>(null);
  const [register, setRegister] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => { api<Weekly>('admin/reports/').then(setReport).catch(e => setError(e.message)); }, []);
  function exportReport() {
    if (!report) return;
    const escape = (value: string | number) => '"' + String(value).replace(/^[=+@-]/, "'$&").replaceAll('"', '""') + '"';
    const text = '\uFEFF' + [['کد', 'نام', 'شب‌های ثبت رشد'], ...report.members.map(m => [m.code, m.name, m.nights])].map(row => row.map(escape).join(',')).join('\r\n');
    const url = URL.createObjectURL(new Blob([text], { type: 'text/csv;charset=utf-8' }));
    const a = document.createElement('a'); a.href = url; a.download = 'weekly-growth.csv'; a.click(); URL.revokeObjectURL(url);
  }
  return <><Title title="مدیریت سایت" subtitle="گزارش‌های هفته و مدیریت اعضا" /><div className="row"><button className="btn" onClick={() => setRegister(true)}>ثبت عضو جدید</button><button className="btn soft" onClick={exportReport} disabled={!report}>دریافت گزارش رشد</button></div>
    {error && <p className="login-error" role="alert">{error}</p>}
    {!report ? <Loading /> : <>
      <Reveal className="card"><h2>ثبت رشد این هفته</h2><div className="report-scroll"><table><thead><tr><th>نام</th><th>کد گروهی</th><th>تعداد شب</th></tr></thead><tbody>{report.members.map(m => <tr key={m.code}><td>{m.name}</td><td>{m.code}</td><td>{fa(m.nights)}</td></tr>)}</tbody></table></div></Reveal>
      <Reveal className="card"><h2>اعضای بدون گزارش</h2>{report.members.filter(m => !m.nights).map(m => <p key={m.code}>{m.name}</p>)}</Reveal>
      <Reveal className="card"><h2>جلسات کارگروه‌ها</h2>{report.groups.map(g => <p key={g.actor__team}>{g.actor__team} · {fa(g.count)} جلسه</p>)}</Reveal>
      <Reveal className="card"><h2>برنامه‌های حلقه‌ها</h2>{report.rings.map(r => <p key={r.actor__ring}>{r.actor__ring} · {fa(r.count)} برنامه</p>)}</Reveal>
    </>}
    <Reveal className="card"><h2>نقش‌ها و مسئولیت‌ها</h2>{data?.directory.map(member => <div className="rank" key={member.code}><span>{member.name} · {member.code}</span>
      <button className="btn soft" onClick={() => setEditing(member)}>ویرایش دسترسی</button>
      <button className="btn soft" onClick={() => setPasswordFor(member)}>تغییر رمز عبور</button></div>)}</Reveal>
    <ReportManagers />
    <CoachTrackingAccess />
    {passwordFor && <PasswordResetDialog member={passwordFor} close={() => setPasswordFor(null)} />}
    {editing && <Modal title={'دسترسی ' + editing.name} close={() => setEditing(null)}><SubmitForm onSubmit={async f => {
      await api('admin/members/' + editing.code + '/roles/', 'PUT', {
        ring: f.get('ring'), team: f.get('team'),
        is_admin: f.get('is_admin') === 'on', is_coach: f.get('is_coach') === 'on',
        is_ring_leader: f.get('is_ring_leader') === 'on', is_workgroup_manager: f.get('is_workgroup_manager') === 'on',
        is_concerned_member: f.get('is_concerned_member') === 'on',
      });
      setEditing(null); await restore(); toast('دسترسی ذخیره شد');
    }}>
      <Field label="حلقه" name="ring" value={editing.ring} /><Field label="کارگروه" name="team" value={editing.team} />
      {([['is_admin', 'ادمین'], ['is_coach', 'مربی'], ['is_ring_leader', 'مسئول حلقه'], ['is_workgroup_manager', 'مسئول کارگروه'], ['is_concerned_member', 'عضو دغدغه‌مند']] as const).map(([key, label]) =>
        <label className="check" key={key}><input type="checkbox" name={key} defaultChecked={editing[key]} />{label}</label>)}
    </SubmitForm></Modal>}
    {register && <Modal title="ثبت عضو جدید" close={() => setRegister(false)}><SubmitForm onSubmit={async f => {
      await api('admin/members/', 'POST', {
        code: f.get('code'), name: f.get('name'), password: f.get('password'), ring: f.get('ring'), team: f.get('team'),
        is_coach: f.get('is_coach') === 'on', is_admin: f.get('is_admin') === 'on',
        is_ring_leader: f.get('is_ring_leader') === 'on', is_workgroup_manager: f.get('is_workgroup_manager') === 'on',
      }); await refresh(); setRegister(false); toast('عضو ثبت شد');
    }}><Field label="کد گروهی" name="code" required /><Field label="نام" name="name" required /><Field label="رمز اولیه" name="password" type="password" required /><Field label="حلقه" name="ring" /><Field label="کارگروه" name="team" />
      {[['is_coach', 'مربی'], ['is_admin', 'ادمین'], ['is_ring_leader', 'مسئول حلقه'], ['is_workgroup_manager', 'مسئول کارگروه']].map(([name, label]) => <label className="check" key={name}><input name={name} type="checkbox" />{label}</label>)}
    </SubmitForm></Modal>}
  </>;
}
