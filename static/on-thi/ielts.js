/* Ôn IELTS 4 tuần: chuyển từ artifact (tmp/on-thi/port.py). Tiến độ lưu trên trình duyệt (localStorage). */
(function(){
'use strict';

/* ---------- tiện ích ---------- */
const $ = (s, r) => (r || document).querySelector(s);
const $$ = (s, r) => Array.from((r || document).querySelectorAll(s));
const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const pad = n => String(n).padStart(2, '0');
const isoOf = d => d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate());
const todayISO = () => isoOf(new Date());
const dm = iso => { const p = iso.split('-'); return Number(p[2]) + '/' + Number(p[1]); };
const dmy = iso => { const p = iso.split('-'); return Number(p[2]) + '/' + Number(p[1]) + '/' + p[0]; };
const dayDiff = (a, b) => Math.round((Date.parse(b + 'T00:00:00') - Date.parse(a + 'T00:00:00')) / 864e5);
const WD = ['Chủ Nhật','Thứ Hai','Thứ Ba','Thứ Tư','Thứ Năm','Thứ Sáu','Thứ Bảy'];
const weekdayOf = iso => WD[new Date(iso + 'T00:00:00').getDay()];
const countWords = t => (String(t).trim().match(/\S+/g) || []).length;
const norm = s => String(s || '').toLowerCase().replace(/[£$€]/g, '').replace(/[^\p{L}\p{N}\s]/gu, '').replace(/\s+/g, ' ').trim();
const same = (a, b) => { const x = norm(a), y = norm(b); if (!x) return false; if (x === y) return true; const xs = x.replace(/\s/g, ''), ys = y.replace(/\s/g, ''); return /^\d+$/.test(ys) && xs === ys; };
const uid = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
const shuffle = a => { const b = a.slice(); for (let i = b.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); const t = b[i]; b[i] = b[j]; b[j] = t; } return b; };

/* ---------- dữ liệu: lộ trình ---------- */
const PHASES = [
  {w:1, name:'Chẩn đoán', from:'2026-11-17', to:'2026-11-22', goal:'Làm đề đầy đủ, tìm điểm yếu.'},
  {w:2, name:'Sửa điểm yếu', from:'2026-11-23', to:'2026-11-29', goal:'Speaking và Reading mỗi ngày.'},
  {w:3, name:'Luyện đề', from:'2026-11-30', to:'2026-12-06', goal:'Làm đề đủ giờ, chữa kỹ lỗi sai.'},
  {w:4, name:'Thi thử', from:'2026-12-07', to:'2026-12-13', goal:'Thi thử như thật, 2 ngày cuối ôn nhẹ.'}
];
const PLAN = {
  '2026-11-17': [['Đề chẩn đoán Listening và Reading trên máy (đề mẫu chính thức trên IELTS.org), bấm giờ như thi thật.', ''], ['Ghi số câu đúng vào phần Điểm.', 'scores'], ['Speaking Part 1: 1 chủ đề, nhờ Claude nhận xét.', 'speaking']],
  '2026-11-18': [['Viết Task 1 (20 phút) và Task 2 (40 phút) liền nhau, nhờ Claude chấm.', 'writing'], ['Speaking Part 2: 1 thẻ đề, nói đủ 2 phút.', 'speaking']],
  '2026-11-19': [['Speaking đủ 3 phần, ghi lỗi hay gặp vào sổ lỗi sai.', 'speaking'], ['Reading: bài True/False/Not Given.', 'reading']],
  '2026-11-20': [['Reading: bài Matching Headings và bài Summary.', 'reading'], ['Speaking Part 3: 1 bộ câu hỏi, dùng mẹo O-R-E-C.', 'speaking']],
  '2026-11-21': [['Ôn 5 dạng đề Task 2, viết 1 bài trong 40 phút.', 'writing'], ['Speaking Part 1: 2 chủ đề, trả lời theo A-R-E.', 'speaking']],
  '2026-11-22': [['Làm 2 bài nghe để giữ phong độ.', 'listening'], ['Ôn thẻ ghi nhớ và xem lại sổ lỗi sai.', 'cards']],
  '2026-11-23': [['Reading: Cambridge IELTS 20, Test 1, Passage 1 (20 phút), chữa kỹ từng câu sai.', ''], ['Speaking Part 2: 2 thẻ đề.', 'speaking']],
  '2026-11-24': [['Writing Task 1 biểu đồ đường, chú ý đoạn Overview.', 'writing'], ['Speaking Part 3: 1 bộ câu hỏi.', 'speaking']],
  '2026-11-25': [['Reading: Cambridge IELTS 20, Test 1, Passage 2 (20 phút).', ''], ['Speaking Part 1: 2 chủ đề.', 'speaking']],
  '2026-11-26': [['Writing Task 2 dạng opinion.', 'writing'], ['Speaking Part 2 và Part 3 cùng một chủ đề.', 'speaking']],
  '2026-11-27': [['Reading: Cambridge IELTS 20, Test 1, Passage 3 (20 phút).', ''], ['Listening: Cambridge IELTS 20, Test 1, Part 3 và Part 4.', '']],
  '2026-11-28': [['Writing Task 1 biểu đồ cột hoặc bảng, rồi Task 2 dạng discussion.', 'writing'], ['Speaking đủ 3 phần, nhờ Claude nhận xét.', 'speaking']],
  '2026-11-29': [['Ôn thẻ nhóm Speaking và Từ vựng.', 'cards'], ['Xem lại sổ lỗi sai tuần 2.', 'scores']],
  '2026-11-30': [['Làm trọn Listening và Reading Cambridge IELTS 20, Test 2 (90 phút). Ghi điểm.', 'scores'], ['Speaking Part 1: 1 chủ đề.', 'speaking']],
  '2026-12-01': [['Làm trọn Writing Test 2 (60 phút), nhờ Claude chấm.', 'writing'], ['Speaking Part 2: 2 thẻ đề.', 'speaking']],
  '2026-12-02': [['Chữa Reading Test 2, ghi lại dạng câu sai nhiều nhất.', 'scores'], ['Speaking Part 3: 1 bộ câu hỏi.', 'speaking']],
  '2026-12-03': [['Làm trọn Listening và Reading Cambridge IELTS 20, Test 3. Ghi điểm.', 'scores'], ['Speaking đủ 3 phần.', 'speaking']],
  '2026-12-04': [['Làm trọn Writing Test 3, nhờ Claude chấm.', 'writing'], ['Speaking Part 2: 2 thẻ đề.', 'speaking']],
  '2026-12-05': [['Luyện lại dạng câu Reading sai nhiều nhất.', 'reading'], ['Writing Task 2 dạng problem-solution.', 'writing']],
  '2026-12-06': [['Speaking Part 2 và Part 3: 2 chủ đề.', 'speaking'], ['Xem lại toàn bộ sổ lỗi sai.', 'scores']],
  '2026-12-07': [['Thi thử 1: Cambridge IELTS 20, Test 4, làm Listening, Reading, Writing liền nhau trên máy. Ghi điểm.', 'scores'], ['Speaking đủ 3 phần ngay sau đó, giống ngày thi.', 'speaking']],
  '2026-12-08': [['Chữa thi thử 1, nhờ Claude chấm bài Writing.', 'writing'], ['Speaking Part 2: 2 thẻ đề.', 'speaking']],
  '2026-12-09': [['Writing: 1 bài Task 2 dạng bạn còn yếu và 1 bài Task 1.', 'writing'], ['Speaking Part 3: 1 bộ câu hỏi.', 'speaking']],
  '2026-12-10': [['Thi thử 2: bài thi thử miễn phí trên máy của IDP Việt Nam. Ghi điểm.', 'scores'], ['Speaking đủ 3 phần.', 'speaking']],
  '2026-12-11': [['Chữa thi thử 2.', 'scores'], ['Speaking Part 1 và Part 2, nói chậm và rõ.', 'speaking']],
  '2026-12-12': [['Ôn nhẹ: thẻ ghi nhớ, câu mẫu, sổ lỗi sai. Không làm đề mới.', 'cards']],
  '2026-12-13': [['Nghỉ ngơi. Chuẩn bị giấy tờ tùy thân đã dùng khi đăng ký thi, ngủ sớm.', '']]
};
const PLAN_DAYS = Object.keys(PLAN).sort();
const TAB_NAMES = {speaking:'Speaking', reading:'Reading', writing:'Writing', listening:'Listening', cards:'Thẻ ghi nhớ', scores:'Điểm'};

/* ---------- dữ liệu: thẻ ghi nhớ ---------- */
const DECKS = [['all','Tất cả'],['meo','Mẹo nhớ'],['w1','Writing Task 1'],['w2','Writing Task 2'],['sp','Speaking'],['vocab','Từ vựng học thuật']];
const CARDS = [
  {id:'m1', deck:'meo', f:'TCLG', b:'4 tiêu chí chấm Writing: Task achievement/response (trả lời đúng đề), Coherence and cohesion (mạch lạc), Lexical resource (từ vựng), Grammatical range and accuracy (ngữ pháp). Nhớ: Tớ Chăm Luyện Giỏi.'},
  {id:'m2', deck:'meo', f:'FLGP', b:'4 tiêu chí chấm Speaking: Fluency and coherence (trôi chảy), Lexical resource (từ vựng), Grammatical range and accuracy (ngữ pháp), Pronunciation (phát âm). Nhớ: Fly Like Good Pilots.'},
  {id:'m3', deck:'meo', f:'3Đ (Listening)', b:'Đọc trước câu hỏi. Đoán loại từ cần điền. Để ý bẫy đổi ý: đáp án thường là thông tin chốt sau cùng.'},
  {id:'m4', deck:'meo', f:'Lướt, Dò, Soát (Reading)', b:'Skim câu đầu mỗi đoạn để nắm ý. Scan tên riêng, con số, từ khóa. Check lại đáp án trong bài.'},
  {id:'m5', deck:'meo', f:'Khớp, Ngược, Không có', b:'TRUE: bài nói giống câu hỏi. FALSE: bài nói ngược lại. NOT GIVEN: bài không nhắc tới.'},
  {id:'m6', deck:'meo', f:'I-O-B-B (Task 1)', b:'Intro, Overview, Body 1, Body 2. Overview là đoạn tổng quan, nêu xu hướng chính, không cần số liệu chi tiết.'},
  {id:'m7', deck:'meo', f:'PEEL (Task 2)', b:'Mỗi đoạn thân bài: Point (ý chính), Explain (giải thích), Example (ví dụ), Link (nối lại đề).'},
  {id:'m8', deck:'meo', f:'A-R-E (Speaking Part 1)', b:'Answer (trả lời), Reason (lý do), Example (ví dụ). 2 đến 3 câu là đủ.'},
  {id:'m9', deck:'meo', f:'O-R-E-C (Speaking Part 3)', b:'Opinion (quan điểm), Reason (lý do), Example (ví dụ), Contrast (mặt ngược lại).'},
  {id:'m10', deck:'meo', f:'Task 2 gấp đôi Task 1', b:'Task 2 tính điểm gấp đôi Task 1. Dành khoảng 40 phút cho Task 2, chỉ khoảng 20 phút cho Task 1.'},
  {id:'a1', deck:'w1', f:'The line graph illustrates ...', b:'Biểu đồ đường cho thấy ... Câu mở bài. Có thể thay illustrates bằng shows hoặc compares.'},
  {id:'a2', deck:'w1', f:'Overall, it is clear that ...', b:'Nhìn chung, có thể thấy rằng ... Câu mở đầu đoạn Overview.'},
  {id:'a3', deck:'w1', f:'rose sharply from X to Y', b:'tăng mạnh từ X lên Y. Ví dụ: The figure rose sharply from 20% to 45%.'},
  {id:'a4', deck:'w1', f:'remained stable at', b:'giữ ổn định ở mức. Ví dụ: Sales remained stable at around 500 units.'},
  {id:'a5', deck:'w1', f:'fluctuated between X and Y', b:'dao động trong khoảng X đến Y.'},
  {id:'a6', deck:'w1', f:'peaked at', b:'đạt đỉnh ở mức. Ví dụ: The number peaked at 92% in 2020.'},
  {id:'a7', deck:'w1', f:'accounted for', b:'chiếm (một tỉ lệ). Ví dụ: Cars accounted for 55% of journeys.'},
  {id:'a8', deck:'w1', f:'the figure for X doubled', b:'số liệu của X tăng gấp đôi.'},
  {id:'a9', deck:'w1', f:'By contrast, ...', b:'Ngược lại, ... Dùng để so sánh hai đối tượng.'},
  {id:'b1', deck:'w2', f:'This essay will argue that ...', b:'Bài luận này sẽ lập luận rằng ... Dùng ở mở bài để nêu rõ quan điểm.'},
  {id:'b2', deck:'w2', f:'It is often argued that ...', b:'Người ta thường cho rằng ... Dùng để giới thiệu ý kiến của người khác.'},
  {id:'b3', deck:'w2', f:'The main reason for this is that ...', b:'Lý do chính là ... Mở đầu phần Explain trong PEEL.'},
  {id:'b4', deck:'w2', f:'For instance, ...', b:'Ví dụ, ... Dùng cho phần Example.'},
  {id:'b5', deck:'w2', f:'Admittedly, ...; however, ...', b:'Phải thừa nhận rằng ..., tuy nhiên ... Dùng để nhượng bộ rồi phản bác.'},
  {id:'b6', deck:'w2', f:'As a result, ...', b:'Kết quả là ...'},
  {id:'b7', deck:'w2', f:'Both views have merit, but ...', b:'Cả hai quan điểm đều có lý, nhưng ... Hợp với dạng discussion.'},
  {id:'b8', deck:'w2', f:'In conclusion, I firmly believe that ...', b:'Tóm lại, tôi tin chắc rằng ... Mở đầu kết bài.'},
  {id:'c1', deck:'sp', f:"That's an interesting question.", b:'Câu giúp bạn có thêm vài giây suy nghĩ.'},
  {id:'c2', deck:'sp', f:"I'd say that ...", b:'Tôi cho là ... Nghe tự nhiên hơn I think.'},
  {id:'c3', deck:'sp', f:'To be honest, ...', b:'Thật lòng mà nói, ...'},
  {id:'c4', deck:'sp', f:'On the other hand, ...', b:'Mặt khác, ... Dùng cho Contrast trong O-R-E-C.'},
  {id:'c5', deck:'sp', f:'Let me think about that for a second.', b:'Để tôi nghĩ một chút. Dùng khi cần thời gian.'},
  {id:'c6', deck:'sp', f:'What I mean is ...', b:'Ý tôi là ... Dùng để nói lại cho rõ hơn.'},
  {id:'c7', deck:'sp', f:"I'd like to talk about ...", b:'Tôi muốn nói về ... Câu mở đầu Part 2.'},
  {id:'v1', deck:'vocab', f:'play a crucial role in', b:'đóng vai trò then chốt trong. Ví dụ: Education plays a crucial role in reducing poverty.'},
  {id:'v2', deck:'vocab', f:'have a detrimental effect on', b:'có tác động có hại tới. Ví dụ: Air pollution has a detrimental effect on public health.'},
  {id:'v3', deck:'vocab', f:'raise awareness of', b:'nâng cao nhận thức về.'},
  {id:'v4', deck:'vocab', f:'address the issue of', b:'giải quyết vấn đề.'},
  {id:'v5', deck:'vocab', f:'a significant proportion of', b:'một tỉ lệ đáng kể của.'},
  {id:'v6', deck:'vocab', f:'be widely regarded as', b:'được nhiều người coi là.'},
  {id:'v7', deck:'vocab', f:'pose a threat to', b:'gây ra mối đe dọa cho.'},
  {id:'v8', deck:'vocab', f:'allocate resources to', b:'phân bổ nguồn lực cho.'},
  {id:'v9', deck:'vocab', f:'a growing body of evidence', b:'ngày càng nhiều bằng chứng.'},
  {id:'v10', deck:'vocab', f:'long-term consequences', b:'hậu quả lâu dài.'}
];

/* ---------- dữ liệu: Reading ---------- */
const READING = [
  {id:'r1', short:'True/False/Not Given', title:'Sleep and memory', kind:'tfng',
   instr:'Do the following statements agree with the information in the passage? Choose TRUE, FALSE or NOT GIVEN.',
   paras:[
    ['A', 'For most of the twentieth century, sleep was often described as a passive state, a period in which the brain simply rested. Today, many researchers see it differently. They argue that sleep is an active process that plays a crucial role in how we learn and remember.'],
    ['B', 'One widely discussed idea is that memories are replayed during sleep. According to this view, information gathered during the day is reactivated at night and gradually moved into longer-term storage. Experiments with students have suggested that people who sleep after learning a list of words tend to recall more of them the next day than those who stay awake for the same length of time.'],
    ['C', 'However, not all types of sleep may contribute in the same way. Some studies link deep sleep with remembering facts, while others connect the stage known as REM sleep with learning skills and with emotional memories. Scientists still disagree about how these stages work together.'],
    ['D', 'The findings have practical implications for students. Staying up all night before an examination may reduce, rather than increase, the amount of information a student can recall. Short daytime naps have also attracted interest, although researchers caution that the benefits appear to vary from person to person.']
   ],
   qs:[
    {q:'In the past, sleep was commonly seen as a time when the brain was inactive.', a:'TRUE', why:'Đoạn A: sleep was often described as a passive state ... the brain simply rested. Inactive là cách nói khác của simply rested.'},
    {q:'All researchers now agree on how the different stages of sleep work together.', a:'FALSE', why:'Đoạn C: Scientists still disagree about how these stages work together. Bài nói ngược lại câu hỏi.'},
    {q:'Students who slept after learning a list of words remembered more of them the next day.', a:'TRUE', why:'Đoạn B: people who sleep after learning a list of words tend to recall more of them the next day.'},
    {q:'Deep sleep is more important than REM sleep for learning a foreign language.', a:'NOT GIVEN', why:'Bài có nói về deep sleep và REM sleep nhưng không so sánh cái nào quan trọng hơn, cũng không nhắc tới học ngoại ngữ.'},
    {q:'Daytime naps help everyone to remember information equally well.', a:'FALSE', why:'Đoạn D: the benefits appear to vary from person to person. Lợi ích khác nhau ở mỗi người, nên không phải ai cũng như nhau.'},
    {q:'The writer recommends that students study for at least eight hours a day.', a:'NOT GIVEN', why:'Bài không nhắc tới số giờ học mỗi ngày. Đừng dùng hiểu biết bên ngoài để trả lời.'}
   ]},
  {id:'r2', short:'Matching Headings', title:'Why cities are planting trees', kind:'headings',
   instr:'The passage has four paragraphs, A to D. Choose the correct heading for each paragraph from the list of headings below. There are more headings than paragraphs.',
   heads:[['i','The hidden costs of caring for trees'],['ii','A natural way to cool the streets'],['iii','Why some residents oppose new trees'],['iv','Choosing trees for tomorrow’s climate'],['v','The link between green spaces and mental health'],['vi','How trees reduce traffic accidents']],
   paras:[
    ['A', 'On hot summer afternoons, the difference between a street lined with mature trees and one without them can be easily felt. Leaves block a large share of direct sunlight, and water released through the leaves cools the surrounding air. For this reason, many city councils now treat tree planting as part of their plans to cope with rising summer temperatures.'],
    ['B', 'Planting a tree, however, is only the beginning. Young trees need regular watering for several years, and older ones must be pruned so that branches do not damage buildings or power lines. Councils also have to replace trees that die early. These expenses are easy to overlook when a planting programme is first announced, and over time they can add up to far more than the price of the trees themselves.'],
    ['C', 'There may also be benefits that are harder to measure. A number of studies have found that people who live near parks and tree-lined streets report lower levels of stress. Researchers are careful to point out that this does not prove that trees are the cause, but many health experts now encourage planners to include more green space in new neighbourhoods.'],
    ['D', 'Finally, councils must decide which trees to plant. A species that grows well in a city’s present climate may struggle if summers become hotter and drier. Some planners therefore choose a wider mix of species, including ones from warmer regions, so that a single drought or disease is less likely to destroy a large part of the city’s trees.']
   ],
   qs:[
    {q:'Paragraph A', a:'ii', why:'Ý chính là lá cây chắn nắng và làm mát không khí, tức là cách làm mát đường phố tự nhiên.'},
    {q:'Paragraph B', a:'i', why:'Đoạn này nói về chi phí tưới, tỉa, thay cây, những chi phí dễ bị bỏ qua (hidden costs).'},
    {q:'Paragraph C', a:'v', why:'Người sống gần công viên báo cáo ít căng thẳng hơn: mối liên hệ giữa không gian xanh và sức khỏe tinh thần.'},
    {q:'Paragraph D', a:'iv', why:'Đoạn này nói về chọn loài cây chịu được mùa hè nóng và khô hơn trong tương lai.'}
   ]},
  {id:'r3', short:'Summary completion', title:'The four-day working week', kind:'summary',
   instr:'Complete the summary below. Choose NO MORE THAN TWO WORDS from the passage for each answer.',
   paras:[
    ['', 'In recent years, a number of companies have experimented with a four-day working week, in which employees work fewer hours for the same pay. Supporters claim that shorter weeks can lead to higher productivity, because staff are less tired and more focused. In several trials, managers reported that the quality of work stayed the same, and many employees said they had more time for family and exercise.'],
    ['', 'Critics, however, point out that the model does not suit every industry. Hospitals, schools and shops, for example, must remain open on fixed days, which makes it difficult to give every worker an extra day off. Some economists also warn that the results of short trials may be too optimistic, since people often work harder when they know they are being observed.'],
    ['', 'For these reasons, many experts suggest that organisations should introduce the change gradually, beginning with a small team and measuring the results carefully before applying it more widely.']
   ],
   summary:['Supporters believe a four-day week can raise ', 0, ' because workers feel less tired. In trials, the ', 1, ' of work did not fall. However, the idea is harder to apply in hospitals, schools and ', 2, '. Some economists think short trials may give results that are too ', 3, '. Experts advise starting with a ', 4, ' before expanding.'],
   qs:[
    {a:['productivity'], why:'Câu: shorter weeks can lead to higher productivity.'},
    {a:['quality'], why:'Câu: the quality of work stayed the same. Did not fall là cách nói khác của stayed the same.'},
    {a:['shops'], why:'Câu: Hospitals, schools and shops ... must remain open on fixed days.'},
    {a:['optimistic'], why:'Câu: the results of short trials may be too optimistic.'},
    {a:['small team'], why:'Câu: beginning with a small team. Viết a small team là 3 từ, vượt giới hạn 2 từ nên bị tính sai.'}
   ]}
];

/* ---------- dữ liệu: Listening ---------- */
const LISTENING = [
  {id:'l1', short:'Part 1: Đặt chỗ khóa học', title:'Booking a language course', instr:'Complete the form below. Write ONE WORD AND/OR A NUMBER for each answer.',
   lines:[
    {who:'Receptionist', voice:'glassy', text:'Good morning, Riverside Language Centre. How can I help you?'},
    {who:'Caller', voice:'airy', text:"Hi. I'd like to sign up for the evening conversation class."},
    {who:'Receptionist', voice:'glassy', text:'Of course. Could I have your surname, please?'},
    {who:'Caller', voice:'airy', text:"Yes, it's Harlow. That's H, A, R, L, O, W."},
    {who:'Receptionist', voice:'glassy', text:"Thank you. And what's the best phone number to reach you on?"},
    {who:'Caller', voice:'airy', text:"It's oh seven seven double oh, nine four three, six one eight."},
    {who:'Receptionist', voice:'glassy', text:'Great. The evening class starts on the twelfth of January and runs for ten weeks.'},
    {who:'Caller', voice:'airy', text:'And how much does it cost?'},
    {who:'Receptionist', voice:'glassy', text:"The full price is one hundred and eighty pounds. But if you pay before the end of December, it's one hundred and fifty."},
    {who:'Caller', voice:'airy', text:"That's good to know. Which room is it in?"},
    {who:'Receptionist', voice:'glassy', text:'It was in Room fourteen last term, but this term it has moved to Room twenty-two, on the second floor.'},
    {who:'Caller', voice:'airy', text:'Do I need to bring anything?'},
    {who:'Receptionist', voice:'glassy', text:'Just a notebook. We provide all the course books.'},
    {who:'Caller', voice:'airy', text:'Perfect, thank you.'}
   ],
   qs:[
    {pre:'Surname:', post:'', a:['harlow'], why:'Người gọi đánh vần H, A, R, L, O, W.'},
    {pre:'Phone number:', post:'', a:['07700943618'], why:'Double oh nghĩa là 00. Số đầy đủ: 07700 943618.'},
    {pre:'Course starts on:', post:'January', a:['12','12th','twelfth'], why:'The twelfth of January.'},
    {pre:'Price if paid before the end of December: £', post:'', a:['150'], why:'Bẫy: 180 là giá đầy đủ. Trả trước cuối tháng 12 thì là 150.'},
    {pre:'Room number:', post:'', a:['22'], why:'Bẫy đổi ý: học kỳ trước là phòng 14, học kỳ này chuyển sang phòng 22.'},
    {pre:'Students should bring a', post:'', a:['notebook'], why:'Just a notebook. Sách do trung tâm cung cấp.'}
   ]},
  {id:'l2', short:'Part 4: Bài giảng', title:'How honeybees share information', instr:'Complete the notes below. Write ONE WORD ONLY for each answer.',
   lines:[
    {who:'Lecturer', voice:'buttery', text:"Today I'd like to look at how honeybees share information about food. When a forager bee finds a good source of nectar, it returns to the hive and performs what is called the waggle dance."},
    {who:'Lecturer', voice:'buttery', text:'The bee moves in a figure-of-eight pattern, and during the central part of the dance it shakes its body from side to side. The direction of this central run tells the other bees which way to fly, measured as an angle from the position of the sun.'},
    {who:'Lecturer', voice:'buttery', text:'The length of the waggle run gives information about distance: the longer the run, the further away the food is.'},
    {who:'Lecturer', voice:'buttery', text:'This behaviour was studied in detail by the Austrian scientist Karl von Frisch, who later shared a Nobel Prize for his work on animal behaviour. Researchers today still debate how precisely other bees read these signals, but the dance remains one of the best-known examples of communication in the animal world.'}
   ],
   qs:[
    {pre:'The bee performs the', post:'dance.', a:['waggle'], why:'What is called the waggle dance.'},
    {pre:'It moves in a figure-of-', post:'pattern.', a:['eight','8'], why:'A figure-of-eight pattern.'},
    {pre:'Direction is shown as an angle from the position of the', post:'.', a:['sun'], why:'Measured as an angle from the position of the sun.'},
    {pre:'A longer run means the food is further', post:'.', a:['away'], why:'The longer the run, the further away the food is.'},
    {pre:'Karl von Frisch was an', post:'scientist.', a:['austrian'], why:'The Austrian scientist Karl von Frisch.'},
    {pre:'He shared a', post:'Prize.', a:['nobel'], why:'Who later shared a Nobel Prize.'}
   ]}
];

/* ---------- dữ liệu: Writing ---------- */
const T1 = [
  {id:'t1a', kind:'line', title:'The graph below shows the percentage of households with internet access in three countries between 2000 and 2020.',
   x:['2000','2005','2010','2015','2020'], max:100, ticks:[0,20,40,60,80,100], unit:'%',
   series:[['Country A',[22,40,61,80,92]],['Country B',[8,17,33,58,81]],['Country C',[38,52,63,68,70]]]},
  {id:'t1b', kind:'bar', title:'The chart below shows the average number of hours per week that students at one college spent on four activities in 2010 and 2020.',
   x:['Studying','Part-time work','Social media','Sport'], max:20, ticks:[0,5,10,15,20], unit:'hours per week',
   series:[['2010',[18,6,3,5]],['2020',[15,11,12,3]]]},
  {id:'t1c', kind:'table', title:'The table below shows the percentage of residents in one city who used different types of transport to travel to work in 1990 and 2020.',
   head:['Type of transport','1990 (%)','2020 (%)'], rows:[['Car','55','40'],['Bus','25','20'],['Train','10','15'],['Bicycle','5','18'],['Walking','5','7']]}
];
const T1_INSTR = 'Summarise the information by selecting and reporting the main features, and make comparisons where relevant. Write at least 150 words.';
const T2 = [
  {type:'Opinion', q:'Some people believe that university education should be free for all students. To what extent do you agree or disagree?'},
  {type:'Discussion', q:'Some people think that governments should spend money on public transport, while others believe it is better to build more roads. Discuss both views and give your own opinion.'},
  {type:'Problem-solution', q:'In many cities, young people find it increasingly difficult to afford their own homes. What are the causes of this problem, and what measures could be taken to solve it?'},
  {type:'Advantages-disadvantages', q:'More and more companies allow employees to work from home. Do the advantages of this trend outweigh the disadvantages?'},
  {type:'Two-part question', q:'Many people now get their news from social media rather than from newspapers. Why is this happening? Is this a positive or negative development?'},
  {type:'Opinion', q:'Some people argue that financial education should be a compulsory subject in secondary schools. To what extent do you agree or disagree?'},
  {type:'Discussion', q:'Some believe that international tourism benefits local communities, while others think it does more harm than good. Discuss both views and give your own opinion.'},
  {type:'Advantages-disadvantages', q:'Online shopping is replacing traditional shopping in many countries. Do the advantages of this development outweigh the disadvantages?'}
];
const T2_INSTR = 'Give reasons for your answer and include any relevant examples from your own knowledge or experience. Write at least 250 words.';

/* ---------- dữ liệu: Speaking ---------- */
const SP1 = [
  {topic:'Studies', qs:['What subject are you studying?','Why did you choose this subject?','What do you find most difficult about your studies?','Do you plan to study further in the future?']},
  {topic:'Hometown', qs:['Where is your hometown?','What do you like most about it?','Has your hometown changed much in recent years?','Would you like to live there in the future?']},
  {topic:'Reading', qs:['Do you enjoy reading?','What kinds of books did you read as a child?','Do you prefer reading on paper or on a screen?','Has the way people read changed in recent years?']},
  {topic:'Weather', qs:["What's the weather like where you live?",'What kind of weather do you like best?','Does the weather affect your mood?','Do you often check the weather forecast?']},
  {topic:'Mobile phones', qs:['How often do you use your phone?','What do you mainly use it for?','Could you live without your phone for a week?','Did you have a phone when you were a child?']}
];
const SP2 = [
  {title:'Describe a skill you learned that you think is useful.', bullets:['what the skill is','how you learned it','how long it took you to learn it'], end:'and explain why you think it is useful.',
   p3:['What skills do young people need most in today’s job market?','Is it better to learn skills at school or at work?','How might technology change the skills people need in the future?']},
  {title:'Describe a time when you had to make an important decision.', bullets:['what the decision was','when you made it','what options you had'], end:'and explain how you felt about the decision.',
   p3:['Do young people today make decisions too quickly?','Should parents help their children make important decisions?','Why do some people find it hard to make decisions?']},
  {title:'Describe a place in your city where you like to spend time.', bullets:['where it is','how often you go there','what you do there'], end:'and explain why you like it.',
   p3:['Why are public spaces important in cities?','How could cities be made more pleasant to live in?','Do you think cities will become more crowded in the future?']},
  {title:'Describe a person who has influenced you.', bullets:['who the person is','how you know them','what they did'], end:'and explain why they influenced you.',
   p3:['Who has more influence on young people, family or friends?','Do celebrities have a positive influence on society?','What qualities make a good role model?']},
  {title:'Describe a website or app that you use often.', bullets:['what it is','how you found it','what you use it for'], end:'and explain why you find it useful.',
   p3:['How has the internet changed the way people learn?','Are there any disadvantages of spending a lot of time online?','Should children’s use of the internet be limited?']},
  {title:'Describe a goal you hope to achieve in the future.', bullets:['what the goal is','why you set it','what you are doing to achieve it'], end:'and explain how you will feel when you achieve it.',
   p3:['Is it important to set goals in life?','Do young people today have different goals from their parents’ generation?','What can people do if they fail to achieve a goal?']}
];

/* ---------- trạng thái và lưu trữ ---------- */
const LS_STATE = 'ielts4w-state-v1', LS_HIST = 'ielts4w-hist-v1', LS_DRAFT = 'ielts4w-draft-v1';
const lsGet = k => { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) : null; } catch (e) { return null; } };
const lsSet = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); return true; } catch (e) { return false; } };
const lsOK = (function(){ try { localStorage.setItem('ielts4w-t','1'); localStorage.removeItem('ielts4w-t'); return true; } catch (e) { return false; } })();
const defaultState = () => ({checks:{}, known:{}, testDate:'2026-12-14', scores:[], errors:[]});
const cleanState = d => { const s = defaultState(); if (d && typeof d === 'object') { if (d.checks && typeof d.checks === 'object') s.checks = Object.assign({}, d.checks); if (d.known && typeof d.known === 'object') s.known = Object.assign({}, d.known); if (typeof d.testDate === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(d.testDate)) s.testDate = d.testDate; if (Array.isArray(d.scores)) s.scores = d.scores.slice(); if (Array.isArray(d.errors)) s.errors = d.errors.slice(); } return s; };

let state = cleanState(lsGet(LS_STATE));
let localHist = lsGet(LS_HIST) || [];
let remoteHist = null;
let db = null, dbOK = false, progressRef = null;
let saveTimer = null, writing = false, writeAgain = false, dirty = false, retries = 0;
let sample = null, tts = null, dict = null;

function setStatus(kind, text){
  const el = $('#save-status');
  el.className = 'pill ' + kind;
  const map = {loading:'Đang tải dữ liệu', synced:'Đã lưu, đồng bộ mọi thiết bị', saving:'Đang lưu', local:'Chỉ lưu trên trình duyệt này', memory:'Chưa lưu được, sẽ mất khi đóng trang', error:'Lưu chưa được, thử lại sau'};
  $('#save-text').textContent = text || map[kind] || '';
}
function localStatus(){ setStatus(lsOK ? 'local' : 'memory'); }

function persist(){
  lsSet(LS_STATE, state);
  dirty = true;
  clearTimeout(saveTimer);
  if (dbOK) setStatus('saving'); else localStatus();
  saveTimer = setTimeout(flush, 700);
}
async function flush(){
  if (!dbOK || !progressRef) { dirty = false; return; }
  if (writing) { writeAgain = true; return; }
  writing = true;
  try {
    await progressRef.set(JSON.parse(JSON.stringify(state)));
    retries = 0;
    setStatus('synced');
  } catch (e) {
    const code = e && e.code;
    if (code === 'unavailable' && retries < 1) { retries++; setTimeout(flush, 1200 + Math.random() * 1200); }
    else if (code === 'quota_exceeded') setStatus('error', 'Bộ nhớ đồng bộ đã đầy');
    else { dbOK = false; localStatus(); }
  }
  writing = false;
  if (writeAgain) { writeAgain = false; flush(); } else { dirty = false; }
}

/* ---------- điều hướng ---------- */
const VIEWS = ['today','speaking','reading','writing','listening','cards','scores'];
function show(v){
  if (VIEWS.indexOf(v) < 0) v = 'today';
  VIEWS.forEach(n => { $('#view-' + n).hidden = n !== v; });
  $$('.tab').forEach(b => b.setAttribute('aria-current', b.dataset.view === v ? 'page' : 'false'));
}
$$('.tab').forEach(b => b.addEventListener('click', () => { const v = b.dataset.view; if (location.hash.slice(1) === v) show(v); else location.hash = v; window.scrollTo(0, 0); }));
window.addEventListener('hashchange', () => show(location.hash.slice(1)));
document.addEventListener('click', e => { const t = e.target.closest('[data-goto]'); if (t) { location.hash = t.dataset.goto; window.scrollTo(0, 0); } });

/* ---------- Hôm nay ---------- */
function phaseOf(iso){ return PHASES.find(p => iso >= p.from && iso <= p.to) || null; }
function taskHTML(day, i, item, prefix){
  const id = day + '-' + i, done = !!state.checks[id];
  const link = item[1] ? '<button class="linkbtn" data-goto="' + item[1] + '">Mở ' + esc(TAB_NAMES[item[1]]) + '</button>' : '<span></span>';
  return '<li class="task' + (done ? ' done' : '') + '"><input type="checkbox" id="' + prefix + id + '" data-task="' + id + '"' + (done ? ' checked' : '') + '><label for="' + prefix + id + '">' + esc(item[0]) + '</label>' + link + '</li>';
}
function renderToday(){
  const t = todayISO();
  let cur = PLAN[t] ? t : (t < PLAN_DAYS[0] ? PLAN_DAYS[0] : null);
  const title = $('#today-title'), phase = $('#today-phase'), list = $('#today-tasks');
  if (!cur) {
    title.textContent = 'Lộ trình đã xong';
    phase.textContent = 'Bạn đã đi hết 4 tuần ôn. Chúc bạn thi tốt.';
    list.innerHTML = '';
  } else {
    const p = phaseOf(cur);
    title.textContent = (cur === t ? 'Hôm nay, ' : 'Bắt đầu từ ') + weekdayOf(cur) + ' ' + dm(cur);
    phase.textContent = p ? 'Tuần ' + p.w + ': ' + p.name + '. ' + p.goal : '';
    list.innerHTML = PLAN[cur].map((it, i) => taskHTML(cur, i, it, 'tt-')).join('');
  }
  const dd = dayDiff(t, state.testDate);
  $('#test-date').value = state.testDate;
  $('#countdown').textContent = dd > 0 ? dd : (dd === 0 ? '0' : '0');
  $('#countdown-label').textContent = dd > 0 ? 'ngày nữa là tới ngày thi' : (dd === 0 ? 'Hôm nay là ngày thi. Chúc bạn thi tốt.' : 'Ngày thi đã qua');
  $('#hdr-sub').textContent = 'Ngày thi ' + dmy(state.testDate) + (dd > 0 ? ' · còn ' + dd + ' ngày' : '');

  let all = 0, doneAll = 0;
  $('#weeks').innerHTML = PHASES.map(p => {
    const days = PLAN_DAYS.filter(d => d >= p.from && d <= p.to);
    let n = 0, k = 0;
    days.forEach(d => PLAN[d].forEach((_, i) => { n++; if (state.checks[d + '-' + i]) k++; }));
    all += n; doneAll += k;
    const open = (t >= p.from && t <= p.to) || (t < PHASES[0].from && p.w === 1);
    const body = days.map(d => '<div class="day' + (d === t ? ' today' : '') + '"><h4>' + weekdayOf(d) + ' ' + dm(d) + (d === t ? ' · hôm nay' : '') + '</h4><ul class="tasks">' + PLAN[d].map((it, i) => taskHTML(d, i, it, 'wk-')).join('') + '</ul></div>').join('');
    return '<details class="week"' + (open ? ' open' : '') + '><summary><span class="wk-name">Tuần ' + p.w + ': ' + esc(p.name) + '<small>' + dm(p.from) + ' đến ' + dm(p.to) + '. ' + esc(p.goal) + '</small></span><span class="bar" aria-hidden="true"><span data-w="' + (n ? Math.round(k / n * 100) : 0) + '%"></span></span><span class="wk-count">' + k + '/' + n + '</span></summary>' + body + '</details>';
  }).join('');
  $('#plan-total').textContent = 'Đã xong ' + doneAll + '/' + all + ' việc';
  $('#plan-bar').style.width = (all ? Math.round(doneAll / all * 100) : 0) + '%';
}
document.addEventListener('change', e => {
  const el = e.target;
  if (el.matches('input[data-task]')) {
    const id = el.dataset.task;
    if (el.checked) state.checks[id] = true; else delete state.checks[id];
    persist(); renderToday();
  }
});
$('#test-date').addEventListener('change', e => { const v = e.target.value; if (/^\d{4}-\d{2}-\d{2}$/.test(v)) { state.testDate = v; persist(); renderToday(); } });

/* ---------- đồng hồ ---------- */
function makeTimer(el, onEnd){
  let total = 0, remain = 0, endAt = 0, running = false, iv = null;
  const fmt = ms => { const s = Math.max(0, Math.ceil(ms / 1000)); return Math.floor(s / 60) + ':' + pad(s % 60); };
  const draw = () => { el.textContent = fmt(remain); el.classList.toggle('low', remain <= 60000 && remain > 0 && total > 120000); };
  const halt = () => { running = false; clearInterval(iv); iv = null; };
  const tick = () => { remain = endAt - Date.now(); if (remain <= 0) { remain = 0; halt(); draw(); if (onEnd) onEnd(); return; } draw(); };
  return {
    set(sec){ halt(); total = sec * 1000; remain = total; draw(); },
    start(){ if (running) return; if (remain <= 0) remain = total; endAt = Date.now() + remain; running = true; iv = setInterval(tick, 250); draw(); },
    pause(){ if (!running) return; remain = endAt - Date.now(); halt(); draw(); },
    get running(){ return running; },
    get done(){ return remain <= 0; }
  };
}

/* ---------- hỏi Claude ---------- */
function parseLoose(v){
  if (v && typeof v === 'object') { if (typeof v.text === 'string' && !('overall' in v)) return parseLoose(v.text); return v; }
  const s = String(v || ''), a = s.indexOf('{'), b = s.lastIndexOf('}');
  if (a < 0 || b <= a) throw {code:'bad_json'};
  return JSON.parse(s.slice(a, b + 1));
}
async function askJSON(prompt){
  if (typeof sample.json === 'function') return parseLoose(await sample.json(prompt, {modelTier:'default'}));
  const r = await sample(prompt, {modelTier:'default'});
  return parseLoose(r && r.text);
}
function askError(e, msgEl){
  const code = e && e.code;
  if (code === 'not_granted') { msgEl.textContent = 'Bạn chưa cho phép trang hỏi Claude, nên phần chấm bài tạm ẩn.'; sample = null; refreshCapsUI(); }
  else if (code === 'rate_limited') msgEl.textContent = 'Claude đang nhận quá nhiều yêu cầu. Bạn thử lại sau ít phút nhé.';
  else if (code === 'bad_json') msgEl.textContent = 'Claude trả lời chưa đúng định dạng. Bạn bấm chấm lại một lần nhé.';
  else msgEl.textContent = 'Chưa chấm được. Bạn thử lại sau nhé.';
  msgEl.className = 'msg bad';
}
const bandNum = v => { const n = Number(v); return isFinite(n) ? Math.max(0, Math.min(9, Math.round(n * 2) / 2)) : null; };
const bandTxt = v => { const n = bandNum(v); return n == null ? '?' : n.toFixed(1); };
function feedbackHTML(fb, opts){
  opts = opts || {};
  const crit = Array.isArray(fb.criteria) ? fb.criteria : [];
  const strengths = Array.isArray(fb.strengths) ? fb.strengths : [];
  const fixes = Array.isArray(fb.fixes) ? fb.fixes : [];
  let h = '<div class="fb"><div class="band-row"><span class="band">' + bandTxt(fb.overall) + '</span><span class="note">band ước tính cho phần này, không phải điểm chính thức</span></div>';
  if (crit.length) h += '<div class="tbl-wrap"><table class="t"><thead><tr><th>Tiêu chí</th><th class="num">Band</th><th>Nhận xét</th></tr></thead><tbody>' + crit.map(c => '<tr><td>' + esc(c.name) + '</td><td class="num">' + bandTxt(c.band) + '</td><td>' + esc(c.comment) + '</td></tr>').join('') + '</tbody></table></div>';
  if (fb.pronunciation_note) h += '<p class="note">' + esc(fb.pronunciation_note) + '</p>';
  if (strengths.length) h += '<div><h3>Điểm tốt</h3><ul>' + strengths.map(s => '<li>' + esc(s) + '</li>').join('') + '</ul></div>';
  if (fixes.length) h += '<div><h3>Câu nên sửa</h3>' + fixes.map(f => '<div class="fix"><div class="orig">' + esc(f.original) + '</div><div class="better">' + esc(f.better) + '</div><div class="why">' + esc(f.why) + '</div></div>').join('') + '</div>';
  if (fb.model_answer) h += '<div><div class="row"><h3 data-s="s3">Câu trả lời mẫu</h3>' + (tts ? '<button class="btn btn-quiet ot-ghost" data-say="' + esc(fb.model_answer) + '">Nghe câu mẫu</button>' : '') + '</div><div class="paper" data-s="s14">' + esc(fb.model_answer) + '</div></div>';
  if (Array.isArray(fb.phrases) && fb.phrases.length) h += '<div><h3>Cụm từ nên dùng</h3><ul>' + fb.phrases.map(p => '<li><b>' + esc(p.en) + '</b>: ' + esc(p.vi) + '</li>').join('') + '</ul></div>';
  if (fb.next_step) h += '<p><b>Bước tiếp theo:</b> ' + esc(fb.next_step) + '</p>';
  if (fixes.length && opts.logSkill) h += '<div><button class="btn btn-quiet" data-logfixes="' + esc(opts.logId) + '">Thêm các lỗi này vào sổ lỗi sai</button></div>';
  return h + '</div>';
}
const fbStore = {};
document.addEventListener('click', e => {
  const s = e.target.closest('[data-say]');
  if (s) { say(s.dataset.say, {voice:'buttery'}); return; }
  const l = e.target.closest('[data-logfixes]');
  if (l) {
    const rec = fbStore[l.dataset.logfixes];
    if (!rec) return;
    (rec.fb.fixes || []).slice(0, 5).forEach(f => state.errors.unshift({id:uid(), date:todayISO(), skill:rec.skill, wrong:String(f.original || '').slice(0, 300), fix:(String(f.better || '') + (f.why ? ' (' + f.why + ')' : '')).slice(0, 400)}));
    persist(); renderErrors();
    l.disabled = true; l.textContent = 'Đã thêm vào sổ lỗi sai';
  }
});

/* ---------- lịch sử Writing và Speaking ---------- */
function allHist(){ return (dbOK && remoteHist) ? remoteHist : localHist; }
async function saveHist(item){
  localHist.unshift(item); localHist = localHist.slice(0, 15); lsSet(LS_HIST, localHist);
  if (dbOK && db) { try { await db.collection('study').doc(item.id).set(item); } catch (e) { if (e && e.code === 'quota_exceeded') setStatus('error', 'Bộ nhớ đồng bộ đã đầy'); } }
  renderHist();
}
function renderHist(){
  const h = allHist();
  const w = h.filter(x => x.kind === 'essay'), s = h.filter(x => x.kind === 'speak');
  const item = x => { fbStore[x.id] = {fb:x.feedback || {}, skill:x.kind === 'essay' ? 'Writing' : 'Speaking'}; return '<li><details><summary><span class="score">' + bandTxt(x.feedback && x.feedback.overall) + '</span><span>' + esc(x.label) + '</span><span class="ot-meta">' + esc(x.at ? dmy(isoOf(new Date(x.at))) : '') + (x.words ? ' · ' + x.words + ' từ' : '') + '</span></summary><p class="note" data-s="s2">' + esc(x.prompt) + '</p><pre>' + esc(x.text) + '</pre>' + feedbackHTML(x.feedback || {}, {logSkill:true, logId:x.id}) + '</details></li>'; };
  $('#w-history').innerHTML = w.length ? w.map(item).join('') : '<li class="note">Chưa có bài nào. Bài bạn nhờ Claude chấm sẽ hiện ở đây.</li>';
  $('#sp-history').innerHTML = s.length ? s.map(item).join('') : '<li class="note">Chưa có lần luyện nào. Các câu trả lời bạn nhờ Claude nhận xét sẽ hiện ở đây.</li>';
}

/* ---------- Speaking ---------- */
let spPart = 1, sp1i = 0, sp2i = 0, sp3i = 0, spQ = 0, spPhase = 'idle';
const spTimer = makeTimer($('#sp-timer'), () => {
  if (spPhase === 'prep') { spPhase = 'talk'; spTimer.set(120); spTimer.start(); $('#sp-timer-label').textContent = 'Bắt đầu nói (tối đa 2 phút)'; $('#sp-timer-btn').textContent = 'Dừng'; }
  else if (spPhase === 'talk') { spPhase = 'idle'; $('#sp-timer-label').textContent = 'Hết 2 phút'; $('#sp-timer-btn').textContent = 'Làm lại từ đầu'; }
});
function spCurrent(){
  if (spPart === 1) { const s = SP1[sp1i]; return {label:'Part 1 · ' + s.topic, qs:s.qs, prompt:'Part 1 topic: ' + s.topic + '. Questions: ' + s.qs.join(' | ')}; }
  if (spPart === 2) { const c = SP2[sp2i]; return {label:'Part 2 · ' + c.title, card:c, prompt:'Part 2 cue card: ' + c.title + ' You should say: ' + c.bullets.join('; ') + '; ' + c.end}; }
  const c = SP2[sp3i]; return {label:'Part 3 · ' + c.title.replace('Describe ', '').replace(/\.$/, ''), qs:c.p3, prompt:'Part 3 discussion questions: ' + c.p3.join(' | ')};
}
function renderSpeaking(){
  $$('#sp-parts button').forEach(b => b.setAttribute('aria-pressed', String(Number(b.dataset.part) === spPart)));
  const cur = spCurrent(), box = $('#sp-question');
  if (spPart === 2) {
    const c = cur.card;
    box.innerHTML = '<h3>' + esc(c.title) + '</h3><p>You should say:</p><ul data-s="s15">' + c.bullets.map(b => '<li>' + esc(b) + '</li>').join('') + '</ul><p>' + esc(c.end) + '</p>';
    $('#sp-howto').textContent = 'Bạn có 1 phút chuẩn bị và ghi chú, rồi nói tối đa 2 phút. Mẹo: ghi từ khóa cho từng gạch đầu dòng, cố nói gần đủ 2 phút.';
  } else {
    box.innerHTML = '<p class="instr">' + (spPart === 1 ? 'Topic: ' + esc(SP1[sp1i].topic) : 'Discussion') + '</p><ol class="qlist">' + cur.qs.map((q, i) => '<li' + (i === spQ ? ' class="cur"' : '') + '>' + esc(q) + '</li>').join('') + '</ol>';
    $('#sp-howto').textContent = spPart === 1 ? 'Trả lời từng câu theo A-R-E: Answer, Reason, Example. Mỗi câu 2 đến 3 câu là đủ.' : 'Trả lời theo O-R-E-C: Opinion, Reason, Example, Contrast. Mỗi câu nói khoảng 4 đến 6 câu.';
  }
  $('#sp-timer-box').hidden = spPart !== 2;
  $('#sp-notes-wrap').hidden = spPart !== 2;
  const lb = $('#sp-listen');
  lb.hidden = !tts;
  lb.textContent = spPart === 2 ? 'Nghe đề' : (spQ === 0 ? 'Nghe câu 1' : (spQ < (cur.qs || []).length ? 'Nghe câu ' + (spQ + 1) : 'Nghe lại từ câu 1'));
  if (spPart === 2 && spPhase === 'idle' && !spTimer.running) { spTimer.set(60); $('#sp-timer-label').textContent = 'Chuẩn bị'; $('#sp-timer-btn').textContent = 'Bắt đầu 1 phút chuẩn bị'; }
}
function resetSpeakingTask(){ spQ = 0; spPhase = 'idle'; spTimer.set(60); $('#sp-answer').value = ''; $('#sp-notes').value = ''; $('#sp-feedback').innerHTML = ''; $('#sp-msg').textContent = ''; updateSpWC(); renderSpeaking(); }
$('#sp-parts').addEventListener('click', e => { const b = e.target.closest('button'); if (!b) return; spPart = Number(b.dataset.part); resetSpeakingTask(); });
$('#sp-next').addEventListener('click', () => { if (spPart === 1) sp1i = (sp1i + 1) % SP1.length; else if (spPart === 2) sp2i = (sp2i + 1) % SP2.length; else sp3i = (sp3i + 1) % SP2.length; resetSpeakingTask(); });
$('#sp-timer-btn').addEventListener('click', () => {
  if (spTimer.running) { spTimer.pause(); spPhase = 'idle'; spTimer.set(60); $('#sp-timer-label').textContent = 'Chuẩn bị'; $('#sp-timer-btn').textContent = 'Bắt đầu 1 phút chuẩn bị'; return; }
  spPhase = 'prep'; spTimer.set(60); spTimer.start(); $('#sp-timer-label').textContent = 'Đang chuẩn bị'; $('#sp-timer-btn').textContent = 'Dừng';
});
$('#sp-listen').addEventListener('click', async () => {
  const cur = spCurrent();
  if (dictOn && dict) { try { await dict.stop(); } catch (e) {} }
  if (spPart === 2) { say(cur.card.title + ' You should say: ' + cur.card.bullets.join(', ') + ', ' + cur.card.end, {voice:'rounded'}); return; }
  if (spQ >= cur.qs.length) spQ = 0;
  const q = cur.qs[spQ];
  const a = $('#sp-answer');
  if (a.value.trim() || spQ > 0) a.value = (a.value.trim() ? a.value.trim() + '\n\n' : '') + '(Q' + (spQ + 1) + ') ';
  else a.value = '(Q1) ';
  spQ++;
  renderSpeaking();
  say(q, {voice:'rounded'});
});
let dictOn = false;
$('#sp-mic').addEventListener('click', () => {
  if (!dict) return;
  if (dictOn) { dict.stop().catch(() => {}); return; }
  if (tts) { try { tts.stop(); } catch (e) {} }
  const p = dict.start();
  if (p && p.catch) p.catch(e => {
    const code = e && e.code;
    if (code === 'not_granted') { dict = null; refreshCapsUI(); $('#sp-msg').className = 'msg'; $('#sp-msg').textContent = 'Micro chưa được cho phép. Bạn vẫn có thể gõ câu trả lời.'; }
    else if (code !== 'dismissed') { $('#sp-msg').className = 'msg'; $('#sp-msg').textContent = 'Chưa bật được micro. Bạn thử lại nhé.'; }
  });
});
function updateSpWC(){ $('#sp-wc').textContent = countWords($('#sp-answer').value.replace(/\(Q\d+\)/g, '')) + ' từ'; }
$('#sp-answer').addEventListener('input', updateSpWC);
$('#sp-clear').addEventListener('click', () => { $('#sp-answer').value = ''; updateSpWC(); });
$('#sp-grade').addEventListener('click', async () => {
  if (!sample) return;
  const msg = $('#sp-msg'), text = $('#sp-answer').value.trim(), words = countWords(text.replace(/\(Q\d+\)/g, ''));
  if (words < 20) { msg.className = 'msg bad'; msg.textContent = 'Câu trả lời còn ngắn quá để nhận xét. Bạn nói thêm nhé.'; return; }
  const cur = spCurrent(), btn = $('#sp-grade');
  const prompt = 'You are an experienced IELTS Speaking examiner. Below is a transcript of a candidate\'s spoken answer (from speech-to-text, so punctuation and some words may be imperfect; markers like (Q1) show which question is being answered).\n'
    + 'Assess it against the public IELTS Speaking band descriptors for: Fluency and Coherence, Lexical Resource, Grammatical Range and Accuracy. Pronunciation cannot be judged from text, so do not give it a band; instead give one short note about it.\n'
    + 'Rules:\n- Give each criterion a band from 0 to 9 in steps of 0.5, plus an overall estimate. Be strict and realistic. The candidate\'s last real Speaking score was 6.5 and the goal is 7.0 or higher.\n'
    + '- Write every comment in simple, everyday Vietnamese with short sentences. Put key English terms in brackets after the Vietnamese. Keep quoted and corrected sentences in English.\n'
    + '- Never use em dashes.\n'
    + '- "fixes": up to 5 sentences taken from the transcript, each with a more natural version and a short reason.\n'
    + '- "model_answer": a natural band 8 answer in English to the same ' + (spPart === 2 ? 'cue card (about 180 words)' : 'questions (about 40 words per question)') + ', in a conversational spoken style.\n'
    + '- "phrases": 3 useful phrases from the model answer, with Vietnamese meaning.\n'
    + 'Return ONLY a JSON object, no other text, with this shape:\n'
    + '{"overall":6.5,"criteria":[{"name":"Fluency and Coherence","band":6.5,"comment":"..."},{"name":"Lexical Resource","band":6.5,"comment":"..."},{"name":"Grammatical Range and Accuracy","band":6.5,"comment":"..."}],"pronunciation_note":"...","strengths":["..."],"fixes":[{"original":"...","better":"...","why":"..."}],"model_answer":"...","phrases":[{"en":"...","vi":"..."}],"next_step":"..."}\n\n'
    + 'Task: ' + cur.prompt + '\n\nTranscript:\n"""\n' + text + '\n"""';
  btn.disabled = true; msg.className = 'msg'; msg.textContent = 'Claude đang nghe lại câu trả lời của bạn...';
  try {
    const fb = await askJSON(prompt);
    const id = 's-' + Date.now();
    fbStore[id] = {fb, skill:'Speaking'};
    $('#sp-feedback').innerHTML = feedbackHTML(fb, {logSkill:true, logId:id});
    msg.textContent = '';
    await saveHist({id, kind:'speak', at:Date.now(), label:cur.label, prompt:cur.prompt, text, words, feedback:fb});
  } catch (e) { askError(e, msg); }
  btn.disabled = false;
});

/* ---------- Reading ---------- */
let rCur = 0;
const rTimer = makeTimer($('#r-timer'), () => { $('#r-timer-btn').textContent = 'Hết giờ, bấm để làm lại'; });
rTimer.set(1200);
$('#r-timer-btn').addEventListener('click', () => {
  if (rTimer.running) { rTimer.pause(); $('#r-timer-btn').textContent = 'Tiếp tục'; return; }
  if (rTimer.done) rTimer.set(1200);
  rTimer.start(); $('#r-timer-btn').textContent = 'Tạm dừng';
});
function renderReadingPick(){
  $('#r-pick').innerHTML = READING.map((r, i) => '<button data-i="' + i + '" aria-pressed="' + (i === rCur) + '">' + esc(r.short) + '</button>').join('');
}
$('#r-pick').addEventListener('click', e => { const b = e.target.closest('button'); if (!b) return; rCur = Number(b.dataset.i); renderReadingPick(); renderReading(); rTimer.set(1200); $('#r-timer-btn').textContent = 'Bấm giờ 20 phút'; });
function renderReading(){
  const r = READING[rCur];
  let qh = '';
  if (r.kind === 'tfng') {
    qh = r.qs.map((q, i) => '<div class="q" data-q="' + i + '"><span class="qnum">' + (i + 1) + '</span><div><div class="qtext">' + esc(q.q) + '</div><div class="row" role="radiogroup" aria-label="Câu ' + (i + 1) + '">' + ['TRUE','FALSE','NOT GIVEN'].map(o => '<label class="choice"><input type="radio" name="r-' + r.id + '-' + i + '" value="' + o + '"><span>' + o + '</span></label>').join('') + '</div><div class="out"></div></div></div>').join('');
  } else if (r.kind === 'headings') {
    qh = '<div class="paper" data-s="s16"><p class="instr">List of Headings</p>' + r.heads.map(h => '<div><b>' + h[0] + '</b>&nbsp;&nbsp;' + esc(h[1]) + '</div>').join('') + '</div>'
      + r.qs.map((q, i) => '<div class="q" data-q="' + i + '"><span class="qnum">' + (i + 1) + '</span><div><label class="qtext" for="rh-' + i + '">' + esc(q.q) + '</label><div><select id="rh-' + i + '"><option value="">Chọn heading</option>' + r.heads.map(h => '<option value="' + h[0] + '">' + h[0] + '</option>').join('') + '</select></div><div class="out"></div></div></div>').join('');
  } else {
    qh = '<div class="paper" data-s="s17">' + r.summary.map(part => typeof part === 'number' ? '<span class="qnum">' + (part + 1) + '</span><input class="gap-input" type="text" id="rs-' + part + '" aria-label="Câu ' + (part + 1) + '" autocomplete="off" spellcheck="false">' : esc(part)).join('') + '</div><div id="rs-out" data-s="s2"></div>';
  }
  $('#r-body').innerHTML = '<div class="panel"><div class="paper"><h3>' + esc(r.title) + '</h3>' + r.paras.map(p => '<p>' + (p[0] ? '<span class="plabel">' + p[0] + '</span>' : '') + esc(p[1]) + '</p>').join('') + '</div></div>'
    + '<div class="panel"><p class="instr">' + esc(r.instr) + '</p>' + qh + '<div class="row" data-s="s10"><button class="btn" id="r-check">Kiểm tra</button><button class="btn btn-quiet" id="r-reset">Làm lại</button><span class="spacer"></span><span class="note" id="r-score"></span></div><div class="row" data-s="s2"><button class="btn btn-quiet" id="r-log" hidden>Thêm câu sai vào sổ lỗi sai</button></div></div>';
  $('#r-check').addEventListener('click', checkReading);
  $('#r-reset').addEventListener('click', renderReading);
  $('#r-log').addEventListener('click', logReading);
}
let rWrong = [];
function checkReading(){
  const r = READING[rCur]; let ok = 0; rWrong = [];
  if (r.kind === 'summary') {
    const out = [];
    r.qs.forEach((q, i) => {
      const inp = $('#rs-' + i), v = inp.value, good = q.a.some(a => same(v, a));
      inp.classList.toggle('ok', good); inp.classList.toggle('bad', !good);
      if (good) ok++; else rWrong.push({n:i + 1, user:v || '(bỏ trống)', a:q.a[0], why:q.why});
      out.push('<div class="explain"><span class="qnum">' + (i + 1) + '</span> ' + (good ? '<b class="res ok">Đúng</b>' : '<b class="res bad">Đáp án: ' + esc(q.a[0]) + '</b>') + '. ' + esc(q.why) + '</div>');
    });
    $('#rs-out').innerHTML = out.join('');
  } else {
    r.qs.forEach((q, i) => {
      let v = '';
      if (r.kind === 'tfng') { const c = $('input[name="r-' + r.id + '-' + i + '"]:checked'); v = c ? c.value : ''; }
      else v = $('#rh-' + i).value;
      const good = v === q.a; if (good) ok++; else rWrong.push({n:i + 1, user:v || '(bỏ trống)', a:q.a, why:q.why, q:q.q});
      $('.q[data-q="' + i + '"] .out', $('#r-body')).innerHTML = '<div class="res ' + (good ? 'ok">Đúng' : 'bad">Chưa đúng. Đáp án: ' + esc(q.a)) + '</div><div class="explain">' + esc(q.why) + '</div>';
    });
  }
  $('#r-score').textContent = 'Đúng ' + ok + '/' + r.qs.length;
  $('#r-log').hidden = rWrong.length === 0;
  if (rTimer.running) { rTimer.pause(); $('#r-timer-btn').textContent = 'Tiếp tục'; }
}
function logReading(){
  const r = READING[rCur];
  rWrong.forEach(w => state.errors.unshift({id:uid(), date:todayISO(), skill:'Reading', wrong:r.short + ', câu ' + w.n + ': chọn ' + w.user, fix:'Đáp án ' + w.a + '. ' + w.why}));
  persist(); renderErrors();
  const b = $('#r-log'); b.disabled = true; b.textContent = 'Đã thêm ' + rWrong.length + ' câu vào sổ lỗi sai';
}

/* ---------- Writing ---------- */
let wTask = 't2', t1i = 0, t2i = 0;
const wTimer = makeTimer($('#w-timer'), () => { $('#w-timer-btn').textContent = 'Hết giờ'; $('#w-msg').className = 'msg bad'; $('#w-msg').textContent = 'Hết giờ. Trong phòng thi, bạn sẽ phải dừng ở đây.'; });
const drafts = lsGet(LS_DRAFT) || {};
const wKey = () => wTask === 't1' ? T1[t1i].id : 't2-' + t2i;
function lineSVG(c){
  const W = 600, H = 314, L = 44, R = 92, T = 30, B = 34, n = c.x.length;
  const X = i => L + i * (W - L - R) / (n - 1), Y = v => T + (1 - v / c.max) * (H - T - B);
  let s = '<svg viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="' + esc(c.title) + '">';
  c.ticks.forEach(v => { s += '<line class="ax" x1="' + L + '" x2="' + (W - R) + '" y1="' + Y(v) + '" y2="' + Y(v) + '"/><text class="axt" x="' + (L - 8) + '" y="' + (Y(v) + 4) + '" text-anchor="end">' + v + '</text>'; });
  c.x.forEach((x, i) => { s += '<text class="axt" x="' + X(i) + '" y="' + (H - 12) + '" text-anchor="middle">' + x + '</text>'; });
  c.series.forEach((ser, k) => {
    const pts = ser[1].map((v, i) => X(i) + ',' + Y(v)).join(' ');
    s += '<polyline class="s' + (k + 1) + '" points="' + pts + '"/>';
    ser[1].forEach((v, i) => { s += '<circle class="d' + (k + 1) + '" cx="' + X(i) + '" cy="' + Y(v) + '" r="3.5"/>'; });
    const last = ser[1][n - 1];
    s += '<text class="lbl" x="' + (X(n - 1) + 10) + '" y="' + (Y(last) + 4) + '">' + esc(ser[0]) + '</text>';
  });
  s += '<text class="axt" x="' + (L - 8) + '" y="' + (T - 16) + '" text-anchor="end">' + esc(c.unit) + '</text>';
  return s + '</svg>';
}
function barSVG(c){
  const W = 600, H = 300, L = 44, R = 16, T = 16, B = 40, n = c.x.length, m = c.series.length;
  const Y = v => T + (1 - v / c.max) * (H - T - B), gw = (W - L - R) / n, bw = Math.min(34, gw / (m + 1.2));
  let s = '<svg viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="' + esc(c.title) + '">';
  c.ticks.forEach(v => { s += '<line class="ax" x1="' + L + '" x2="' + (W - R) + '" y1="' + Y(v) + '" y2="' + Y(v) + '"/><text class="axt" x="' + (L - 8) + '" y="' + (Y(v) + 4) + '" text-anchor="end">' + v + '</text>'; });
  c.x.forEach((x, i) => {
    const cx = L + gw * i + gw / 2;
    c.series.forEach((ser, k) => { const v = ser[1][i], x0 = cx - (m * bw) / 2 + k * bw; s += '<rect class="b' + (k + 1) + '" x="' + (x0 + 1) + '" y="' + Y(v) + '" width="' + (bw - 2) + '" height="' + (Y(0) - Y(v)) + '" rx="2"/>'; });
    s += '<text class="axt" x="' + cx + '" y="' + (H - 18) + '" text-anchor="middle">' + esc(x) + '</text>';
  });
  return s + '</svg><div class="legend">' + c.series.map((ser, k) => '<span><i class="ot-sw-' + (k ? '2' : '1') + '"></i>' + esc(ser[0]) + '</span>').join('') + '<span>Đơn vị: ' + esc(c.unit) + '</span></div>';
}
function t1DataText(c){
  if (c.kind === 'table') return 'Table data: ' + c.head.join(' | ') + '; ' + c.rows.map(r => r.join(' | ')).join('; ');
  return 'Chart data (' + c.unit + '): categories ' + c.x.join(', ') + '. ' + c.series.map(s => s[0] + ': ' + s[1].join(', ')).join('. ');
}
function renderWriting(){
  $$('#w-pick button').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.task === wTask)));
  const box = $('#w-prompt');
  if (wTask === 't1') {
    const c = T1[t1i];
    let vis = '';
    if (c.kind === 'line') vis = '<div class="chart">' + lineSVG(c) + '</div>';
    else if (c.kind === 'bar') vis = '<div class="chart">' + barSVG(c) + '</div>';
    else vis = '<div class="tbl-wrap"><table class="t" data-s="s18"><thead><tr>' + c.head.map((h, i) => '<th' + (i ? ' class="num"' : '') + '>' + esc(h) + '</th>').join('') + '</tr></thead><tbody>' + c.rows.map(r => '<tr>' + r.map((v, i) => '<td' + (i ? ' class="num"' : '') + '>' + esc(v) + '</td>').join('') + '</tr>').join('') + '</tbody></table></div>';
    box.innerHTML = '<p class="instr">Writing Task 1 · khoảng 20 phút</p><p>' + esc(c.title) + '</p><p>' + esc(T1_INSTR) + '</p>' + vis + '<p class="note" data-s="s14">Số liệu do Claude đặt ra để luyện tập.</p>';
  } else {
    const t = T2[t2i];
    box.innerHTML = '<p class="instr">Writing Task 2 · khoảng 40 phút · dạng ' + esc(t.type) + '</p><p>' + esc(t.q) + '</p><p>' + esc(T2_INSTR) + '</p>';
  }
  $('#w-text').value = drafts[wKey()] || '';
  wTimer.set(wTask === 't1' ? 1200 : 2400);
  $('#w-timer-btn').textContent = 'Bắt đầu';
  $('#w-feedback').innerHTML = ''; $('#w-msg').textContent = '';
  updateWC();
}
function updateWC(){
  const n = countWords($('#w-text').value), min = wTask === 't1' ? 150 : 250;
  const el = $('#w-count');
  el.textContent = 'Words: ' + n + ' / tối thiểu ' + min;
  el.style.color = n >= min ? 'var(--good)' : '';
}
let draftTimer = null;
$('#w-text').addEventListener('input', () => { updateWC(); clearTimeout(draftTimer); draftTimer = setTimeout(() => { drafts[wKey()] = $('#w-text').value; lsSet(LS_DRAFT, drafts); }, 500); });
$('#w-pick').addEventListener('click', e => { const b = e.target.closest('button'); if (!b) return; wTask = b.dataset.task; renderWriting(); });
$('#w-new').addEventListener('click', () => { if (wTask === 't1') t1i = (t1i + 1) % T1.length; else t2i = (t2i + 1) % T2.length; renderWriting(); });
$('#w-timer-btn').addEventListener('click', () => {
  if (wTimer.running) { wTimer.pause(); $('#w-timer-btn').textContent = 'Tiếp tục'; return; }
  if (wTimer.done) wTimer.set(wTask === 't1' ? 1200 : 2400);
  wTimer.start(); $('#w-timer-btn').textContent = 'Tạm dừng';
});
$('#w-timer-reset').addEventListener('click', () => { wTimer.set(wTask === 't1' ? 1200 : 2400); $('#w-timer-btn').textContent = 'Bắt đầu'; });
$('#w-clear').addEventListener('click', () => { $('#w-text').value = ''; drafts[wKey()] = ''; lsSet(LS_DRAFT, drafts); updateWC(); });
$('#w-grade').addEventListener('click', async () => {
  if (!sample) return;
  const msg = $('#w-msg'), text = $('#w-text').value.trim(), words = countWords(text);
  if (words < 60) { msg.className = 'msg bad'; msg.textContent = 'Bài còn ngắn quá để chấm. Bạn viết thêm nhé.'; return; }
  const isT1 = wTask === 't1', min = isT1 ? 150 : 250;
  const crit = isT1 ? ['Task Achievement','Coherence and Cohesion','Lexical Resource','Grammatical Range and Accuracy'] : ['Task Response','Coherence and Cohesion','Lexical Resource','Grammatical Range and Accuracy'];
  const taskText = isT1 ? T1[t1i].title + ' ' + T1_INSTR + '\n' + t1DataText(T1[t1i]) : T2[t2i].q + ' ' + T2_INSTR;
  const prompt = 'You are an experienced IELTS Academic Writing examiner. Assess the candidate\'s Writing ' + (isT1 ? 'Task 1' : 'Task 2') + ' response below against the four public IELTS Writing band descriptor criteria: ' + crit.join(', ') + '.\n'
    + 'Rules:\n- Give each criterion a band from 0 to 9 in steps of 0.5, and an overall band estimate for this task. Be strict and realistic, like a real examiner.\n'
    + '- The minimum length is ' + min + ' words; this response has ' + words + ' words. Apply the usual effect of being under length if it is too short.\n'
    + (isT1 ? '- Check especially whether there is a clear overview of the main features and whether data is reported accurately against the data given.\n' : '- Check especially whether all parts of the question are answered and the position is clear throughout.\n')
    + '- Write every comment in simple, everyday Vietnamese with short sentences. Put key English terms in brackets after the Vietnamese. Keep quoted and corrected sentences in English.\n'
    + '- Never use em dashes.\n'
    + '- "fixes": up to 5 sentences taken from the response, each with an improved version and a short reason.\n'
    + 'Return ONLY a JSON object, no other text, with this shape:\n'
    + '{"overall":7,"criteria":[{"name":"' + crit[0] + '","band":7,"comment":"..."}],"strengths":["..."],"fixes":[{"original":"...","better":"...","why":"..."}],"next_step":"..."}\n'
    + 'Include all four criteria in "criteria", 2 or 3 strengths, and one concrete next step.\n\n'
    + 'Task:\n' + taskText + '\n\nCandidate response:\n"""\n' + text + '\n"""';
  const btn = $('#w-grade');
  btn.disabled = true; msg.className = 'msg'; msg.textContent = 'Claude đang chấm bài, thường mất khoảng nửa phút...';
  try {
    const fb = await askJSON(prompt);
    const id = 'w-' + Date.now();
    fbStore[id] = {fb, skill:'Writing'};
    $('#w-feedback').innerHTML = feedbackHTML(fb, {logSkill:true, logId:id});
    msg.textContent = '';
    await saveHist({id, kind:'essay', at:Date.now(), label:(isT1 ? 'Task 1' : 'Task 2 · ' + T2[t2i].type), prompt:isT1 ? T1[t1i].title : T2[t2i].q, text, words, feedback:fb});
  } catch (e) { askError(e, msg); }
  btn.disabled = false;
});

/* ---------- Listening ---------- */
let lCur = 0; const lPlayed = {}; let ttsState = 'idle';
function renderListeningPick(){ $('#l-pick').innerHTML = LISTENING.map((l, i) => '<button data-i="' + i + '" aria-pressed="' + (i === lCur) + '">' + esc(l.short) + '</button>').join(''); }
$('#l-pick').addEventListener('click', e => { const b = e.target.closest('button'); if (!b) return; if (tts) { try { tts.stop(); } catch (x) {} } lCur = Number(b.dataset.i); renderListeningPick(); renderListening(); });
function renderListening(){
  const l = LISTENING[lCur];
  const played = !!lPlayed[l.id], exam = $('#l-exam').checked;
  const playBtn = tts ? '<button class="btn" id="l-play"' + (exam && played && ttsState !== 'speaking' ? ' disabled' : '') + '>' + (ttsState === 'speaking' ? 'Dừng' : (played ? (exam ? 'Đã nghe 1 lần' : 'Nghe lại') : 'Bắt đầu nghe')) + '</button>' : '';
  $('#l-body').innerHTML = '<div class="panel"><div class="row">' + playBtn + '<span class="spacer"></span><button class="btn btn-quiet" id="l-show">Xem lời thoại</button></div><div id="l-script" hidden data-s="s6"></div></div>'
    + '<div class="panel"><div class="paper"><h3>' + esc(l.title) + '</h3><p class="instr">' + esc(l.instr) + '</p>' + l.qs.map((q, i) => '<div class="q" data-q="' + i + '" data-s="s18"><span class="qnum">' + (i + 1) + '</span><div>' + esc(q.pre) + ' <input class="gap-input" type="text" id="lq-' + i + '" aria-label="Câu ' + (i + 1) + '" autocomplete="off" spellcheck="false"> ' + esc(q.post) + '<div class="out"></div></div></div>').join('') + '</div>'
    + '<div class="row" data-s="s10"><button class="btn" id="l-check">Kiểm tra</button><button class="btn btn-quiet" id="l-reset">Làm lại</button><span class="spacer"></span><span class="note" id="l-score"></span></div></div>';
  const pb = $('#l-play'); if (pb) pb.addEventListener('click', playListening);
  $('#l-show').addEventListener('click', () => { const s = $('#l-script'); s.hidden = !s.hidden; $('#l-show').textContent = s.hidden ? 'Xem lời thoại' : 'Ẩn lời thoại'; if (!s.hidden) s.innerHTML = '<div class="paper">' + l.lines.map(x => '<p><span class="plabel">' + esc(x.who) + '</span>' + esc(x.text) + '</p>').join('') + '</div>'; });
  $('#l-check').addEventListener('click', checkListening);
  $('#l-reset').addEventListener('click', () => { delete lPlayed[l.id]; renderListening(); });
}
$('#l-exam').addEventListener('change', renderListening);
async function playListening(){
  const l = LISTENING[lCur];
  if (!tts) return;
  if (ttsState === 'speaking') { try { tts.stop(); } catch (e) {} return; }
  if ($('#l-exam').checked && lPlayed[l.id]) return;
  if (dictOn && dict) { try { await dict.stop(); } catch (e) {} }
  lPlayed[l.id] = true;
  const rate = Number($('#l-rate').value) || 1;
  try { await tts.speak(l.lines.map(x => ({text:x.text, voice:x.voice, rate, language:'en'}))); }
  catch (e) { ttsFail(e, $('#l-tts-note')); }
  renderListeningButtons();
}
function renderListeningButtons(){
  const pb = $('#l-play'); if (!pb) return;
  const l = LISTENING[lCur], played = !!lPlayed[l.id], exam = $('#l-exam').checked;
  pb.textContent = ttsState === 'speaking' ? 'Dừng' : (played ? (exam ? 'Đã nghe 1 lần' : 'Nghe lại') : 'Bắt đầu nghe');
  pb.disabled = exam && played && ttsState !== 'speaking';
}
function checkListening(){
  const l = LISTENING[lCur]; let ok = 0;
  l.qs.forEach((q, i) => {
    const inp = $('#lq-' + i), v = inp.value, good = q.a.some(a => same(v, a));
    inp.classList.toggle('ok', good); inp.classList.toggle('bad', !good); if (good) ok++;
    $('.q[data-q="' + i + '"] .out', $('#l-body')).innerHTML = '<div class="res ' + (good ? 'ok">Đúng' : 'bad">Đáp án: ' + esc(q.a[0])) + '</div><div class="explain">' + esc(q.why) + '</div>';
  });
  $('#l-score').textContent = 'Đúng ' + ok + '/' + l.qs.length;
}

/* ---------- giọng đọc ---------- */
function ttsFail(e, el){
  const code = e && e.code;
  if (code === 'not_granted') { tts = null; refreshCapsUI(); if (el) el.textContent = 'Giọng đọc đã bị tắt trên trang này. Bạn có thể bấm Xem lời thoại để đọc.'; }
  else if (code === 'busy') { if (el) el.textContent = 'Micro đang bật. Tắt micro rồi bấm nghe lại nhé.'; }
  else if (code === 'rate_limited') { if (el) el.textContent = 'Giọng đọc đang bận. Bạn thử lại sau ít phút.'; }
}
async function say(text, opts){
  if (!tts) return;
  try { await tts.speak(String(text).slice(0, 2000), Object.assign({language:'en'}, opts || {})); }
  catch (e) { ttsFail(e, $('#sp-msg')); }
}

/* ---------- Thẻ ghi nhớ ---------- */
let cDeck = 'all', cOrder = [], cIdx = 0, cFlip = false;
function buildCards(){
  const only = $('#c-unknown').checked;
  cOrder = CARDS.filter(c => (cDeck === 'all' || c.deck === cDeck) && (!only || !state.known[c.id])).map(c => c.id);
  cIdx = Math.min(cIdx, Math.max(0, cOrder.length - 1)); cFlip = false;
}
function renderCards(){
  $('#c-decks').innerHTML = DECKS.map(d => '<button data-d="' + d[0] + '" aria-pressed="' + (d[0] === cDeck) + '">' + esc(d[1]) + '</button>').join('');
  const knownN = CARDS.filter(c => state.known[c.id]).length;
  const card = $('#c-card');
  if (!cOrder.length) { card.innerHTML = '<span class="back">Bạn đã nhớ hết thẻ trong nhóm này. Bỏ chọn "Chỉ ôn thẻ chưa nhớ" để ôn lại.</span>'; $('#c-count').textContent = 'Đã nhớ ' + knownN + '/' + CARDS.length; return; }
  const c = CARDS.find(x => x.id === cOrder[cIdx]);
  card.innerHTML = cFlip ? '<span><span class="back">' + esc(c.b) + '</span><span class="hint">' + esc(c.f) + '</span></span>' : '<span><span class="front">' + esc(c.f) + '</span><span class="hint">' + (state.known[c.id] ? 'Đã nhớ · ' : '') + 'Bấm để lật thẻ</span></span>';
  $('#c-count').textContent = 'Thẻ ' + (cIdx + 1) + '/' + cOrder.length + ' · Đã nhớ ' + knownN + '/' + CARDS.length;
  $('#c-speak').hidden = !tts || c.deck === 'meo';
}
$('#c-decks').addEventListener('click', e => { const b = e.target.closest('button'); if (!b) return; cDeck = b.dataset.d; cIdx = 0; buildCards(); renderCards(); });
$('#c-unknown').addEventListener('change', () => { cIdx = 0; buildCards(); renderCards(); });
$('#c-card').addEventListener('click', () => { cFlip = !cFlip; renderCards(); });
const cNext = () => { if (!cOrder.length) return; cIdx = (cIdx + 1) % cOrder.length; cFlip = false; renderCards(); };
$('#c-prev').addEventListener('click', () => { if (!cOrder.length) return; cIdx = (cIdx - 1 + cOrder.length) % cOrder.length; cFlip = false; renderCards(); });
$('#c-again').addEventListener('click', () => { const id = cOrder[cIdx]; if (id && state.known[id]) { delete state.known[id]; persist(); } cNext(); });
$('#c-known').addEventListener('click', () => {
  const id = cOrder[cIdx]; if (!id) return;
  if (!state.known[id]) { state.known[id] = true; persist(); }
  if ($('#c-unknown').checked) { buildCards(); renderCards(); } else cNext();
});
$('#c-speak').addEventListener('click', () => { const c = CARDS.find(x => x.id === cOrder[cIdx]); if (c) say(c.f.replace(/\.\.\./g, ''), {voice:'buttery'}); });
document.addEventListener('keydown', e => {
  if ($('#view-cards').hidden || e.target.matches('input,textarea,select')) return;
  if (e.key === 'ArrowRight') { e.preventDefault(); cNext(); }
  else if (e.key === 'ArrowLeft') { e.preventDefault(); $('#c-prev').click(); }
  else if (e.key === ' ' && e.target === document.body) { e.preventDefault(); cFlip = !cFlip; renderCards(); }
});

/* ---------- Điểm và lỗi sai ---------- */
$('#s-date').value = todayISO();
function numOrNull(v, max, step){ if (v === '' || v == null) return null; const n = Number(v); if (!isFinite(n) || n < 0 || n > max) return undefined; return step === 1 ? Math.round(n) : Math.round(n * 2) / 2; }
$('#s-form').addEventListener('submit', e => {
  e.preventDefault();
  const msg = $('#s-msg');
  const L = numOrNull($('#s-l').value, 40, 1), R = numOrNull($('#s-r').value, 40, 1), W = numOrNull($('#s-w').value, 9, .5), S = numOrNull($('#s-s').value, 9, .5);
  if ([L, R, W, S].some(x => x === undefined)) { msg.className = 'msg bad'; msg.textContent = 'Listening, Reading từ 0 đến 40. Writing, Speaking từ 0 đến 9.'; return; }
  if ([L, R, W, S].every(x => x === null)) { msg.className = 'msg bad'; msg.textContent = 'Bạn nhập ít nhất một điểm nhé.'; return; }
  state.scores.push({id:uid(), date:$('#s-date').value || todayISO(), test:$('#s-test').value.trim().slice(0, 80), L, R, W, S, note:$('#s-note').value.trim().slice(0, 200)});
  state.scores.sort((a, b) => a.date < b.date ? -1 : (a.date > b.date ? 1 : 0));
  persist(); renderScores();
  ['#s-test','#s-l','#s-r','#s-w','#s-s','#s-note'].forEach(s => { $(s).value = ''; });
  msg.className = 'msg ok'; msg.textContent = 'Đã lưu điểm.';
});
function renderScores(){
  const sc = state.scores;
  const t = $('#s-table');
  t.innerHTML = sc.length ? '<thead><tr><th>Ngày</th><th>Đề</th><th class="num">L /40</th><th class="num">R /40</th><th class="num">W</th><th class="num">S</th><th>Ghi chú</th><th></th></tr></thead><tbody>' + sc.slice().reverse().map(s => '<tr><td>' + esc(dm(s.date)) + '</td><td>' + esc(s.test) + '</td><td class="num">' + (s.L == null ? '' : s.L) + '</td><td class="num">' + (s.R == null ? '' : s.R) + '</td><td class="num">' + (s.W == null ? '' : Number(s.W).toFixed(1)) + '</td><td class="num">' + (s.S == null ? '' : Number(s.S).toFixed(1)) + '</td><td>' + esc(s.note) + '</td><td><button class="linkbtn" data-delscore="' + esc(s.id) + '">Xóa</button></td></tr>').join('') + '</tbody>' : '<tbody><tr><td class="note">Chưa có điểm nào. Sau đề chẩn đoán ngày 17/11, bạn ghi điểm ở form phía trên.</td></tr></tbody>';
  const pts = sc.filter(s => s.L != null || s.R != null);
  const ch = $('#s-chart');
  if (pts.length < 2) { ch.innerHTML = '<p class="note">Cần ít nhất 2 lần ghi điểm Listening hoặc Reading để vẽ biểu đồ.</p>'; return; }
  const W = 600, H = 240, Lm = 36, Rm = 70, T = 14, B = 30, n = pts.length;
  const X = i => Lm + (n === 1 ? 0 : i * (W - Lm - Rm) / (n - 1)), Y = v => T + (1 - v / 40) * (H - T - B);
  let s = '<svg viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="Số câu đúng Listening và Reading qua các đề">';
  [0, 10, 20, 30, 40].forEach(v => { s += '<line class="ax" x1="' + Lm + '" x2="' + (W - Rm) + '" y1="' + Y(v) + '" y2="' + Y(v) + '"/><text class="axt" x="' + (Lm - 6) + '" y="' + (Y(v) + 4) + '" text-anchor="end">' + v + '</text>'; });
  pts.forEach((p, i) => { s += '<text class="axt" x="' + X(i) + '" y="' + (H - 10) + '" text-anchor="middle">' + esc(dm(p.date)) + '</text>'; });
  [['L', 1, 'Listening'], ['R', 2, 'Reading']].forEach(([k, cls, name]) => {
    const seq = pts.map((p, i) => p[k] == null ? null : [X(i), Y(p[k]), p[k]]).filter(Boolean);
    if (!seq.length) return;
    if (seq.length > 1) s += '<polyline class="s' + cls + '" points="' + seq.map(q => q[0] + ',' + q[1]).join(' ') + '"/>';
    seq.forEach(q => { s += '<circle class="d' + cls + '" cx="' + q[0] + '" cy="' + q[1] + '" r="3.5"/>'; });
    const last = seq[seq.length - 1];
    s += '<text class="lbl" x="' + (last[0] + 8) + '" y="' + (last[1] + 4 + (cls === 2 ? 10 : -4)) + '">' + name + ' ' + last[2] + '</text>';
  });
  ch.innerHTML = s + '</svg>';
}
$('#e-form').addEventListener('submit', e => {
  e.preventDefault();
  const wrong = $('#e-wrong').value.trim(), fix = $('#e-fix').value.trim(), msg = $('#e-msg');
  if (!wrong) { msg.className = 'msg bad'; msg.textContent = 'Bạn ghi lỗi trước nhé.'; return; }
  state.errors.unshift({id:uid(), date:todayISO(), skill:$('#e-skill').value, wrong:wrong.slice(0, 300), fix:fix.slice(0, 400)});
  persist(); renderErrors();
  $('#e-wrong').value = ''; $('#e-fix').value = ''; msg.className = 'msg ok'; msg.textContent = 'Đã thêm.';
});
function renderErrors(){
  const er = state.errors;
  $('#e-table').innerHTML = er.length ? '<thead><tr><th>Ngày</th><th>Kỹ năng</th><th>Lỗi</th><th>Cách sửa</th><th></th></tr></thead><tbody>' + er.map(x => '<tr><td>' + esc(dm(x.date)) + '</td><td>' + esc(x.skill) + '</td><td>' + esc(x.wrong) + '</td><td>' + esc(x.fix) + '</td><td><button class="linkbtn" data-delerr="' + esc(x.id) + '">Xóa</button></td></tr>').join('') + '</tbody>' : '<tbody><tr><td class="note">Chưa có lỗi nào. Lỗi từ phần chấm bài và bài Reading có thể thêm vào đây bằng một nút bấm.</td></tr></tbody>';
}
document.addEventListener('click', e => {
  const a = e.target.closest('[data-delscore]');
  if (a) { state.scores = state.scores.filter(s => s.id !== a.dataset.delscore); persist(); renderScores(); return; }
  const b = e.target.closest('[data-delerr]');
  if (b) { state.errors = state.errors.filter(x => x.id !== b.dataset.delerr); persist(); renderErrors(); }
});

/* ---------- khả năng của Claude ---------- */
let sampleKnown = false, ttsKnown = false, lastCapKey = '';
function refreshCapsUI(){
  $('#w-grade').hidden = !sample;
  $('#sp-grade').hidden = !sample;
  $('#sp-mic').hidden = !dict;
  $('#l-tts-note').textContent = tts ? 'Giọng đọc do Claude phát. Bấm Bắt đầu nghe, làm bài trong lúc nghe, rồi bấm Kiểm tra.' : (ttsKnown ? 'Giọng đọc chỉ có khi mở trang trong Claude trên Chrome hoặc ứng dụng Claude trên máy tính. Bạn vẫn có thể bấm Xem lời thoại để luyện.' : '');
  const n = 'Phần chấm bằng Claude chỉ có khi mở trang trong Claude.';
  ['#w-msg', '#sp-msg'].forEach(s => {
    const el = $(s);
    if (!sample && sampleKnown && !el.textContent) el.textContent = n;
    if (sample && el.textContent === n) el.textContent = '';
  });
  const key = [!!sample, !!tts, !!dict].join();
  if (key !== lastCapKey) { lastCapKey = key; renderSpeaking(); renderListening(); renderCards(); }
}
function renderAll(){ renderToday(); buildCards(); renderCards(); renderScores(); renderErrors(); renderHist(); }

async function getClaude(){
  return window.otNenTang || null;
}
async function initCaps(){
  const cl = await getClaude();
  if (!cl) { sampleKnown = ttsKnown = true; localStatus(); lastCapKey = ''; refreshCapsUI(); return; }
  let got = false;
  const loadTimer = setTimeout(() => { if (!got) { if (dbOK) setStatus('local', 'Chưa kết nối được dữ liệu đồng bộ'); else localStatus(); } }, 10000);
  cl.use('db').then(d => {
    db = d;
    if (!d) { got = true; clearTimeout(loadTimer); localStatus(); return; }
    dbOK = true;
    progressRef = d.doc('study/progress');
    progressRef.onSnapshot(snap => {
      if (!snap.metadata || !snap.metadata.fromCache) { got = true; clearTimeout(loadTimer); }
      if (dirty || writing) return;
      if (snap.exists) { state = cleanState(snap.data()); lsSet(LS_STATE, state); renderAll(); }
      if (dbOK && got) setStatus('synced');
    }, () => { got = true; clearTimeout(loadTimer); dbOK = false; localStatus(); });
    d.collection('study').where('kind', 'in', ['essay', 'speak']).orderBy('at', 'desc').limit(40).onSnapshot(qs => {
      remoteHist = qs.docs.map(x => Object.assign({id:x.id}, x.data()));
      renderHist();
    }, () => {});
  }).catch(() => { got = true; clearTimeout(loadTimer); localStatus(); });
  cl.use('sample').then(s => { sample = s || null; sampleKnown = true; refreshCapsUI(); }).catch(() => { sampleKnown = true; refreshCapsUI(); });
  cl.use('tts').then(t => {
    tts = t || null; ttsKnown = true;
    if (tts && typeof tts.onState === 'function') tts.onState(({state:st}) => { ttsState = st; renderListeningButtons(); });
    refreshCapsUI();
  }).catch(() => { ttsKnown = true; refreshCapsUI(); });
  cl.use('dictation').then(d => {
    dict = d || null;
    if (dict) {
      dict.onPartial(({text}) => { $('#sp-partial').textContent = text || ''; });
      dict.onFinal(({text}) => { const a = $('#sp-answer'); a.value = (a.value && !/\s$/.test(a.value) ? a.value + ' ' : a.value) + (text || ''); $('#sp-partial').textContent = ''; updateSpWC(); });
      dict.onState(({state:st}) => { dictOn = st === 'listening'; const b = $('#sp-mic'); b.textContent = dictOn ? 'Tắt micro' : 'Bật micro'; b.classList.toggle('on', dictOn); if (!dictOn) $('#sp-partial').textContent = ''; });
    }
    refreshCapsUI();
  }).catch(() => {});
}

/* ---------- khởi động ---------- */
setStatus('loading');
renderReadingPick(); renderReading();
renderListeningPick(); renderListening();
renderWriting(); renderSpeaking();
renderAll();
refreshCapsUI();
show(location.hash.slice(1));
initCaps();
})();

/* Trang dùng CSP không cho style nội dòng: vị trí, độ rộng tính lúc chạy nằm ở data-l, data-w và được gán bằng
   JavaScript (CSSOM được phép) mỗi khi khung vẽ lại. */
(function(){
  function apply(root){ root.querySelectorAll('[data-l],[data-w]').forEach(function(el){ if (el.dataset.l) el.style.left = el.dataset.l; if (el.dataset.w) el.style.width = el.dataset.w; }); }
  apply(document);
  new MutationObserver(function(){ apply(document); }).observe(document.body, {childList:true, subtree:true});
})();
