import { example } from './api.js';

const copy = {
  en: ['Ask for pending tasks, event progress, or today’s schedule.', ' You can assign or update tasks.', ' You can start or complete work assigned to you or your team.', 'Assign stage decoration to production by 5 PM today.', 'Mark task #1 as completed.', 'Show today’s pending tasks'],
  hi: ['बाकी काम, इवेंट की प्रगति या आज का कार्यक्रम पूछिए।', ' आप काम सौंप सकते हैं या उसमें बदलाव कर सकते हैं।', ' आप अपने या अपनी टीम के काम को शुरू या पूरा कर सकते हैं।', 'प्रोडक्शन टीम को मंच की सजावट का काम आज शाम 5 बजे तक सौंप दो।', 'टास्क नंबर 1 कम्प्लीट करो।', 'आज के बाकी काम बताओ'],
  hinglish: ['Pending tasks, event progress ya aaj ka schedule poochhiye.', ' Aap task assign ya update kar sakte hain.', ' Apne ya apni team ke task ko start ya complete kar sakte hain.', example, 'Task number 1 complete karo.', 'Aaj ke pending tasks batao'],
};

const intelligence = {
  en: ['Readiness examples', 'Is the event ready?', 'Show pending critical tasks', 'Show operational risks'],
  hi: ['तैयारी के उदाहरण', 'क्या इवेंट तैयार है?', 'बाकी ज़रूरी काम बताओ', 'इवेंट के जोखिम बताओ'],
  hinglish: ['Readiness examples', 'Event ready hai kya?', 'Pending critical tasks batao', 'Event risks batao'],
};

export function assistantGuidance(language, manager, writable) {
  const [read, managerHint, memberHint, assign, complete, query] = copy[language];
  const [intelligenceLabel, ...intelligenceExamples] = intelligence[language];
  return {
    intelligenceLabel, intelligenceExamples,
    greeting: read + (writable ? (manager ? managerHint : memberHint) : ''),
    example: writable ? (manager ? assign : complete) : query,
  };
}
