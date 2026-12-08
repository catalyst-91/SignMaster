// Built-in motivational quotes (short, widely published sayings). Used by the quote widget and the
// quotes screensaver; a data source can replace them with an organisation's own list.
export type Quote = { text: string; author: string; tags?: string[] };

export const QUOTES: Quote[] = [
  { text: "The secret of getting ahead is getting started.", author: "Mark Twain", tags: ["work"] },
  { text: "It always seems impossible until it's done.", author: "Nelson Mandela", tags: ["perseverance"] },
  { text: "Well done is better than well said.", author: "Benjamin Franklin", tags: ["work"] },
  { text: "Quality is not an act, it is a habit.", author: "Will Durant", tags: ["work"] },
  { text: "Whether you think you can or you think you can't, you're right.", author: "Henry Ford", tags: ["mindset"] },
  { text: "Coming together is a beginning; keeping together is progress; working together is success.", author: "Henry Ford", tags: ["team"] },
  { text: "Alone we can do so little; together we can do so much.", author: "Helen Keller", tags: ["team"] },
  { text: "Act as if what you do makes a difference. It does.", author: "William James", tags: ["mindset"] },
  { text: "Energy and persistence conquer all things.", author: "Benjamin Franklin", tags: ["perseverance"] },
  { text: "The best way out is always through.", author: "Robert Frost", tags: ["perseverance"] },
  { text: "Do what you can, with what you have, where you are.", author: "Theodore Roosevelt", tags: ["mindset"] },
  { text: "Believe you can and you're halfway there.", author: "Theodore Roosevelt", tags: ["mindset"] },
  { text: "Nothing will work unless you do.", author: "Maya Angelou", tags: ["work"] },
  { text: "Great things are done by a series of small things brought together.", author: "Vincent van Gogh", tags: ["work"] },
  { text: "Simplicity is the ultimate sophistication.", author: "Leonardo da Vinci", tags: ["design"] },
  { text: "The journey of a thousand miles begins with one step.", author: "Lao Tzu", tags: ["perseverance"] },
  { text: "Done is better than perfect.", author: "Sheryl Sandberg", tags: ["work"] },
  { text: "If you want to go fast, go alone. If you want to go far, go together.", author: "African proverb", tags: ["team"] },
  { text: "Talent wins games, but teamwork and intelligence win championships.", author: "Michael Jordan", tags: ["team"] },
  { text: "Small deeds done are better than great deeds planned.", author: "Peter Marshall", tags: ["work"] },
  { text: "You miss 100% of the shots you don't take.", author: "Wayne Gretzky", tags: ["mindset"] },
  { text: "Success is not final, failure is not fatal: it is the courage to continue that counts.", author: "Winston Churchill", tags: ["perseverance"] },
  { text: "The only way to do great work is to love what you do.", author: "Steve Jobs", tags: ["work"] },
  { text: "In the middle of difficulty lies opportunity.", author: "Albert Einstein", tags: ["mindset"] },
  { text: "What we think, we become.", author: "Buddha", tags: ["mindset"] },
  { text: "Keep your face always toward the sunshine, and shadows will fall behind you.", author: "Walt Whitman", tags: ["wellbeing"] },
  { text: "Happiness is not something ready made. It comes from your own actions.", author: "Dalai Lama", tags: ["wellbeing"] },
  { text: "Take care of your body. It's the only place you have to live.", author: "Jim Rohn", tags: ["wellbeing"] },
  { text: "Safety is no accident.", author: "Workplace saying", tags: ["safety"] },
  { text: "Think safe, work safe, home safe.", author: "Workplace saying", tags: ["safety"] },
  { text: "The customer's perception is your reality.", author: "Kate Zabriskie", tags: ["service"] },
  { text: "Make a customer, not a sale.", author: "Katherine Barchetti", tags: ["service"] },
  { text: "Innovation distinguishes between a leader and a follower.", author: "Steve Jobs", tags: ["innovation"] },
  { text: "The best time to plant a tree was 20 years ago. The second best time is now.", author: "Chinese proverb", tags: ["mindset"] },
  { text: "Strive not to be a success, but rather to be of value.", author: "Albert Einstein", tags: ["work"] },
  { text: "Everything you've ever wanted is on the other side of fear.", author: "George Addair", tags: ["mindset"] },
  { text: "Hard work beats talent when talent doesn't work hard.", author: "Tim Notke", tags: ["work"] },
  { text: "Start where you are. Use what you have. Do what you can.", author: "Arthur Ashe", tags: ["mindset"] },
  { text: "Opportunities don't happen. You create them.", author: "Chris Grosser", tags: ["innovation"] },
  { text: "Be the change that you wish to see in the world.", author: "Mahatma Gandhi", tags: ["mindset"] },
  { text: "Courage is grace under pressure.", author: "Ernest Hemingway", tags: ["perseverance"] },
  { text: "A goal without a plan is just a wish.", author: "Antoine de Saint-Exupéry", tags: ["work"] },
  { text: "Excellence is not a skill, it's an attitude.", author: "Ralph Marston", tags: ["work"] },
  { text: "Today a reader, tomorrow a leader.", author: "Margaret Fuller", tags: ["learning"] },
  { text: "Live as if you were to die tomorrow. Learn as if you were to live forever.", author: "Mahatma Gandhi", tags: ["learning"] },
  { text: "The expert in anything was once a beginner.", author: "Helen Hayes", tags: ["learning"] },
  { text: "Creativity is intelligence having fun.", author: "Albert Einstein", tags: ["innovation"] },
  { text: "Celebrate what you want to see more of.", author: "Tom Peters", tags: ["team"] },
  { text: "Kindness is a language which the deaf can hear and the blind can see.", author: "Mark Twain", tags: ["wellbeing"] },
  { text: "Every accomplishment starts with the decision to try.", author: "John F. Kennedy", tags: ["mindset"] },
];

/** Deterministic pick so every screen in a sync group shows the same quote for the same slot. */
export function quoteFor(slot: number, list: Quote[] = QUOTES, tag?: string): Quote {
  const pool = tag ? list.filter((q) => (q.tags || []).indexOf(tag) >= 0) : list;
  const src = pool.length ? pool : list;
  return src[((slot % src.length) + src.length) % src.length];
}
