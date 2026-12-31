import { useEffect, useState, useRef } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { motion, useReducedMotion } from 'framer-motion';
import { api, dateLabel, fa, today, upload, Post, Growth, Form, User, Indicator } from '../api';
import { useApp } from '../context';
import { Avatar, AvatarUpload, Field, FilePicker, Icon, JalaliDatePicker, Loading, Modal, PlanDialog, Reveal, SubmitForm, Title } from '../components';

function daysAgo(count: number) {
  return new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Tehran', year: 'numeric', month: '2-digit', day: '2-digit' })
    .format(new Date(Date.now() - count * 86_400_000));
}

export function GrowthPage() {
  const { data, user, refresh, toast } = useApp();
  const [plan, setPlan] = useState(false);
  const [leisureOpen, setLeisureOpen] = useState(false);
  const [trackedParameters, setTrackedParameters] = useState<string[]>([]);
  const [trackedIndicators, setTrackedIndicators] = useState<Indicator[]>([]);
  const [indicatorAnswers, setIndicatorAnswers] = useState<Record<string, string | boolean>>({});
  const [day, setDay] = useState(today());
  const current = data?.growth.find(g => g.day === day && g.userId === user?.code);
  const isToday = day === today();
  const [leisure, setLeisure] = useState(current?.leisure || '');
  const [answering, setAnswering] = useState<Form | null>(null);
  const [builder, setBuilder] = useState(false);
  const choices = [['خواب', 'sleep'], ['ورزش', 'leisureSport'], ['بازی', 'game'], ['شبکه‌های اجتماعی', 'social']];
  useEffect(() => {
    let active = true;
    api<{ parameters: string[]; indicators: Indicator[] }>('growth/tracking/')
      .then(result => {
        if (!active) return;
        setTrackedParameters(Array.isArray(result.parameters) ? result.parameters : []);
        setTrackedIndicators(Array.isArray(result.indicators) ? result.indicators : []);
      })
      .catch(() => { if (active) { setTrackedParameters([]); setTrackedIndicators([]); } });
    return () => { active = false; };
  }, [user?.code]);
  useEffect(() => {
    const saved: Record<string, string | boolean> = {};
    (current?.indicators || []).forEach(row => {
      saved[row.id] = row.type === 'checkbox' ? Boolean(row.value) : String(row.value ?? '');
    });
    setIndicatorAnswers(saved);
  }, [current?.day]);
  useEffect(() => { setLeisure(current?.leisure || ''); }, [current?.day]);
  const tracked = (parameter: string) => trackedParameters.includes(parameter);
  const setAnswer = (id: string, value: string | boolean) =>
    setIndicatorAnswers(current => ({ ...current, [id]: value }));
  return <>
    <Title title="رشد فردی" subtitle="ثبت ورزش، مطالعه، مهارت و فعالیت‌های روزانه" extra={<button className="iconbtn" aria-label="برنامه و کتاب من" onClick={() => setPlan(true)}><Icon name="plans" /></button>} />
    <div className="growth-date-row"><JalaliDatePicker value={day} onChange={setDay} min={daysAgo(30)} max={today()} />{current && <span className="badge">{isToday ? 'گزارش امروز ثبت شده' : 'گزارش این روز ثبت شده'}</span>}</div>
    <Reveal className="growth-main"><SubmitForm key={day} className="card daily-growth-form" label={current ? (isToday ? 'به‌روزرسانی گزارش امروز' : 'به‌روزرسانی گزارش این روز') : (isToday ? 'ثبت رشد امروز' : 'ثبت رشد این روز')} onSubmit={async f => {
      const proof = await upload(f.get('proof') as File, 'proof');
      const indicators: Record<string, string | boolean> = {};
      trackedIndicators.forEach(item => {
        indicators[item.id] = indicatorAnswers[item.id] ?? (item.type === 'checkbox' ? false : '');
      });
      const record = {
        day, dateJalali: dateLabel(day + 'T12:00:00'), sport: Number(f.get('sport')), study: Number(f.get('study')), reading: Number(f.get('reading')),
        skillTitle: f.get('skillTitle'), learned: f.get('learned'), practice: f.get('practice'), responsibility: f.get('responsibility'),
        leisure, publish: f.get('publish') === 'on', proof: proof?.url || current?.proof || '',
        proofName: (f.get('proof') as File)?.name || current?.proofName || '',
        indicators,
      };
      await api('growth/', 'PUT', record); await refresh(); toast('گزارش رشد ذخیره شد');
    }}>
      <div className="top"><h2>امروزت چطور گذشت؟</h2><Icon name="growth" /></div>
      {!!trackedParameters.length && <p className="tracking-request-note">موارد نشان‌دار، شاخص‌های درخواستی مربی شما هستند.</p>}
      <div className="growth-grid"><div className={'growth-tile ' + (tracked('sport') ? 'coach-requested' : '')}><Icon name="sport" /><label htmlFor="sport">ورزش {tracked('sport') && <small>درخواست مربی</small>}</label><input id="sport" name="sport" type="number" min="0" max="24" step=".25" defaultValue={current?.sport || 0} required /><small>ساعت</small></div>
        <div className={'growth-tile ' + (tracked('study') ? 'coach-requested' : '')}><Icon name="study" /><label htmlFor="study">درس {tracked('study') && <small>درخواست مربی</small>}</label><input id="study" name="study" type="number" min="0" max="24" step=".25" defaultValue={current?.study || 0} required /><small>ساعت</small></div>
        <div className={'growth-tile ' + (tracked('reading') ? 'coach-requested' : '')}><Icon name="book" /><label htmlFor="reading">مطالعه {tracked('reading') && <small>درخواست مربی</small>}</label><input id="reading" name="reading" type="number" min="0" max="10000" step="1" defaultValue={current?.reading || 0} required /><small>صفحه</small></div></div>
      <div className={'skill ' + (tracked('skill') ? 'coach-requested' : '')}><h3>مسیر مهارت من {tracked('skill') && <small>درخواست مربی</small>}</h3><Field name="skillTitle" label="۱. عنوان مبحث تدریس‌شده" value={current?.skillTitle} maxLength={250} />
        <Field name="learned" label="۲. چه چیزی از این مبحث یاد گرفتی؟" type="textarea" value={current?.learned} maxLength={10000} />
        <Field name="practice" label="۳. امروز چه کار عملی انجام دادی؟" type="textarea" value={current?.practice} maxLength={10000} />
        <FilePicker name="proof" label="۴. مستندات فعالیت" existing={current?.proofName} /></div>
      <div className={tracked('responsibility') ? 'coach-requested' : ''}><Field name="responsibility" label={tracked('responsibility') ? 'مسئولیت‌پذیری · درخواست مربی' : 'مسئولیت گروهی'} type="textarea" value={current?.responsibility} /></div>
      <div className={'field ' + (tracked('leisure') ? 'coach-requested' : '')}><span>اوقات فراغت {tracked('leisure') && <small>درخواست مربی</small>}</span><button type="button" className="leisure-trigger" aria-expanded={leisureOpen} onClick={() => setLeisureOpen(!leisureOpen)}>{leisure || 'از حال خوب امروزت بگو'}</button>
        {leisureOpen && <div className="leisure-options">{choices.map(([label, icon]) => <button type="button" key={label} aria-pressed={leisure === label} onClick={() => { setLeisure(label); setLeisureOpen(false); }}><Icon name={icon} /><span>{label}</span></button>)}</div>}</div>
      {!!trackedIndicators.length && <div className="growth-indicators">
        <h3>شاخص‌های اختصاصی مربی</h3>
        {trackedIndicators.map(item => item.type === 'radio'
          ? <div className="field growth-indicator" key={item.id}>
            <span>{item.label}{item.required && <small> · اجباری</small>}</span>
            <div className="indicator-radios">{item.options.map(option => <label className="check" key={option}>
              <input type="radio" name={'ind_' + item.id} value={option}
                checked={indicatorAnswers[item.id] === option} required={item.required}
                onChange={() => setAnswer(item.id, option)} /><span>{option}</span></label>)}</div></div>
          : item.type === 'checkbox'
          ? <label className="check growth-indicator" key={item.id}>
            <input type="checkbox" checked={Boolean(indicatorAnswers[item.id])}
              onChange={event => setAnswer(item.id, event.target.checked)} /><span>{item.label}</span></label>
          : <label className="field growth-indicator" key={item.id}>
            <span>{item.label}{item.required && <small> · اجباری</small>}</span>
            {item.type === 'textarea'
              ? <textarea value={String(indicatorAnswers[item.id] ?? '')} required={item.required} maxLength={4000}
                onChange={event => setAnswer(item.id, event.target.value)} />
              : <input type={item.type === 'number' ? 'number' : 'text'} value={String(indicatorAnswers[item.id] ?? '')}
                required={item.required} onChange={event => setAnswer(item.id, event.target.value)} />}
            {item.type === 'number' && item.unit && <small>{item.unit}</small>}
          </label>)}
      </div>}
      <label className="growth-publish-option"><input type="checkbox" name="publish" defaultChecked={current?.publish === true} /><span><strong>گزارشم در پست‌ها منتشر شود</strong><small>خلاصهٔ ورزش، درس، مطالعه و عنوان مهارت برای اعضا نمایش داده می‌شود.</small></span></label>
    </SubmitForm></Reveal>
    <div className="sectionhead"><h2>فرم‌های کارگروه‌ها</h2>{user?.is_workgroup_manager && <button className="btn soft" onClick={() => setBuilder(true)}>ایجاد فرم</button>}</div>
    {data?.forms.length ? data.forms.map(form => <Reveal className="card" key={form.id}><span className="badge">{form.team}</span><h3>{form.title}</h3><button className="btn soft" onClick={() => setAnswering(form)}>تکمیل فرم</button></Reveal>) : <div className="card">هنوز فرم فعالی نداریم.</div>}
    {plan && <PlanDialog close={() => setPlan(false)} />}
    {answering && <Modal title={answering.title} close={() => setAnswering(null)}><SubmitForm onSubmit={async f => {
      await api('forms/' + answering.id + '/answers/', 'PUT', { answers: answering.questions.map((_, i) => f.get('q' + i)) }); await refresh(); setAnswering(null);
    }}>{answering.questions.map((q, i) => <Field key={i} name={'q' + i} label={q} value={data?.answers.find(a => a.form_id === answering.id)?.answers[i]} type="textarea" required />)}</SubmitForm></Modal>}
    {builder && <Modal title="فرم تازه" close={() => setBuilder(false)}><SubmitForm onSubmit={async f => {
      await api('forms/', 'POST', { title: f.get('title'), questions: String(f.get('questions')).split('\n').filter(Boolean) }); await refresh(); setBuilder(false);
    }}><Field label="عنوان فرم" name="title" required /><Field label="پرسش‌ها، هر پرسش در یک خط" name="questions" type="textarea" required /></SubmitForm></Modal>}
  </>;
}
