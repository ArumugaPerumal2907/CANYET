export type Book = {
  id: number | string
  title: string
  author: string
  category: string
  description: string
  color: string
  accent: string
  progress?: number
  chapters: string[]
  isUploaded?: boolean
  pageCount?: number
  filename?: string
}

export const books: Book[] = [
  {
    id: 1, title: 'The Psychology of Money', author: 'Morgan Housel',
    category: 'Psychology & Finance',
    description: 'Timeless lessons on wealth, greed, happiness and the way people think about money.',
    color: '#263b50', accent: '#d6b48c', progress: 38,
    chapters: ['Introduction', 'No One Is Crazy', 'Luck & Risk', 'Never Enough']
  },
  {
    id: 2, title: 'Atomic Habits', author: 'James Clear',
    category: 'Personal Development',
    description: 'An evidence-based approach to building good habits and breaking bad ones.',
    color: '#dce4d5', accent: '#304b37', progress: 64,
    chapters: ['The Fundamentals', 'How Habits Shape Identity', 'The Four Laws']
  },
  {
    id: 3, title: 'Deep Work', author: 'Cal Newport',
    category: 'Productivity',
    description: 'Rules for focused success in a distracted world.',
    color: '#e8d9bd', accent: '#453c32',
    chapters: ['Deep Work Is Valuable', 'The Rules', 'Work Deeply']
  },
  {
    id: 4, title: 'Thinking, Fast and Slow', author: 'Daniel Kahneman',
    category: 'Psychology',
    description: 'An exploration of the two systems that drive the way we think.',
    color: '#d9dce8', accent: '#343d61',
    chapters: ['The Characters of the Story', 'Attention and Effort', 'The Lazy Controller']
  },
  {
    id: 5, title: 'The Alchemist', author: 'Paulo Coelho',
    category: 'Literature',
    description: 'A journey about dreams, purpose and discovering the world.',
    color: '#e6d3aa', accent: '#795a2b',
    chapters: ['The Beginning', 'The Journey', 'The Treasure']
  },
  {
    id: 6, title: 'Introduction to AI', author: 'CANYET Learning',
    category: 'Technology',
    description: 'An introductory journey through artificial intelligence and intelligent systems.',
    color: '#c9e1e6', accent: '#255267',
    chapters: ['What is AI?', 'Machine Learning', 'Neural Networks']
  },
]
export const sampleText = [
  'We all make decisions based on our personal experiences. Those experiences may be tiny compared with what happens in the world, but they shape the way we think about money, risk, opportunity and happiness.',
  'A person who grew up in poverty thinks about risk and reward differently from someone who grew up wealthy. A person who experienced a financial crisis may approach an investment differently from someone who has only seen a growing market.',
  'Nobody is crazy. People make financial decisions based on the information they have, their own experiences, and the mental models they have developed over time.',
]
