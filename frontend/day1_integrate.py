from pathlib import Path
import re

app_path = Path("src/App.tsx")
app = app_path.read_text(encoding="utf-8-sig")

# 1. Import the mentor API
if 'from "./services/mentor"' not in app:
    app = app.replace(
        "import './App.css'",
        "import './App.css'\nimport { askMentor, type MentorMessage } from './services/mentor'"
    )

# 2. Add conversation state
anchor = "const [bookmarked, setBookmarked] = useState(false)"
if anchor in app and "const [messages, setMessages]" not in app:
    app = app.replace(
        anchor,
        anchor + """
  const [messages, setMessages] = useState<MentorMessage[]>([])
  const [loading, setLoading] = useState(false)
  const [mentorError, setMentorError] = useState('')
"""
    )

# 3. Add the actual send-message function
anchor = """  const navItems = ["""
handler = """
  const sendMessage = async (text?: string) => {
    const question = (text ?? prompt).trim()
    if (!question || loading) return

    const updatedMessages: MentorMessage[] = [
      ...messages,
      { role: 'user', content: question }
    ]

    setMessages(updatedMessages)
    setPrompt('')
    setLoading(true)
    setMentorError('')

    try {
      const result = await askMentor({
        book_title: selectedBook.title,
        chapter_title: selectedBook.chapters[chapter],
        passage: sampleText.join('\\n\\n'),
        question,
        history: messages.slice(-8)
      })

      setMessages(current => [
        ...current,
        { role: 'assistant', content: result.answer }
      ])
    } catch (error) {
      setMentorError(
        error instanceof Error ? error.message : 'Unable to contact CONNECT Mentor.'
      )
    } finally {
      setLoading(false)
    }
  }

"""
if "const sendMessage = async" not in app:
    app = app.replace(anchor, handler + anchor)

# 4. Replace inactive mentor conversation with live chat
pattern = r'<div className="ai-conversation">.*?(?=\s*<div className="ai-input-area">)'
replacement = """
                <div className="ai-conversation">
                  {messages.length === 0 ? (
                    <>
                      <div className="mentor-welcome">
                        <div className="mentor-avatar"><Sparkles size={18}/></div>
                        <strong>Let's explore this together.</strong>
                        <p>Ask about a concept, request an analogy or understand this chapter in another language.</p>
                      </div>
                      <div className="suggestion-label">TRY ASKING</div>
                      {[
                        'Explain this chapter simply',
                        'Give me a real-world analogy',
                        'Explain in Tamil',
                        'What are the key ideas?'
                      ].map(s => (
                        <button className="suggestion" key={s}
                          onClick={() => sendMessage(s)} disabled={loading}>
                          {s}<ArrowRight size={14}/>
                        </button>
                      ))}
                    </>
                  ) : (
                    <div className="chat-messages">
                      {messages.map((message, index) => (
                        <div key={index}
                          className={`chat-message ${message.role}`}>
                          <strong>{message.role === 'user' ? 'You' : 'CONNECT Mentor'}</strong>
                          <p>{message.content}</p>
                        </div>
                      ))}
                    </div>
                  )}

                  {loading && (
                    <div className="mentor-loading">
                      <Sparkles size={15}/> CONNECT is thinking...
                    </div>
                  )}

                  {mentorError && (
                    <div className="mentor-error">
                      {mentorError}
                      <button onClick={() => sendMessage()}>Retry</button>
                    </div>
                  )}
                </div>
"""
app, count = re.subn(pattern, replacement, app, count=1, flags=re.S)
if count != 1:
    raise SystemExit("Could not safely locate the AI conversation panel. No App.tsx changes saved.")

# 5. Activate send button and Enter key
app = app.replace(
    '<textarea value={prompt} onChange={e => setPrompt(e.target.value)} placeholder="Ask your reading mentor..." rows={3}/>',
    '''<textarea value={prompt}
      onChange={e => setPrompt(e.target.value)}
      onKeyDown={e => {
        if (e.key === 'Enter' && !e.shiftKey) {
          e.preventDefault()
          void sendMessage()
        }
      }}
      placeholder="Ask your reading mentor..." rows={3}/>'''
)

app = app.replace(
    '<button disabled={!prompt.trim()} title="Sarvam integration pending"><Send size={16}/></button>',
    '<button disabled={!prompt.trim() || loading} onClick={() => void sendMessage()} title="Send message"><Send size={16}/></button>'
)

app = app.replace(
    '<span><Languages size={14}/> Language-aware</span>',
    '<span><Languages size={14}/> Sarvam AI · Language-aware</span>'
)

app_path.write_text(app, encoding="utf-8")

# 6. Create the Vite development proxy
Path("vite.config.ts").write_text("""import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    proxy: {
      '/api': {
        target: 'http://localhost:8000',
        changeOrigin: true,
      },
      '/health': {
        target: 'http://localhost:8000',
        changeOrigin: true,
      },
    },
  },
})
""", encoding="utf-8")

# 7. Use same-origin proxy from frontend
service_path = Path("src/services/mentor.ts")
service = service_path.read_text(encoding="utf-8-sig")
service = service.replace('const API_URL = "http://localhost:8000";', 'const API_URL = "";')
service_path.write_text(service, encoding="utf-8")

# 8. Add chat styling
css_path = Path("src/App.css")
css = css_path.read_text(encoding="utf-8-sig")

css += """

/* CONNECT live AI mentor */
.chat-messages { display: flex; flex-direction: column; gap: 14px; }
.chat-message { padding: 12px; border-radius: 9px; font-size: 11px; line-height: 1.8; overflow-wrap: anywhere; }
.chat-message.user { background: #edf2eb; margin-left: 20px; }
.chat-message.assistant { background: #f7f9f5; border: 1px solid #e9eee6; margin-right: 10px; }
.chat-message strong { display: block; color: #547255; font-size: 10px; margin-bottom: 6px; }
.chat-message p { white-space: pre-wrap; line-height: 1.85; color: #50564d; }
.mentor-loading { display: flex; align-items: center; gap: 8px; color: #66836a; font-size: 10px; padding: 12px 2px; }
.mentor-error { padding: 11px; margin-top: 12px; background: #fff1ef; color: #a23d32; border-radius: 7px; font-size: 10px; line-height: 1.6; overflow-wrap: anywhere; }
.mentor-error button { display: block; margin-top: 8px; border: 0; background: transparent; color: #8c3027; font-weight: 700; }
.ai-input-area textarea { font-family: inherit; line-height: 1.6; }
.ai-input-bottom button:disabled { opacity: .4; cursor: not-allowed; }
.chat-message, .book-paragraph { unicode-bidi: plaintext; }
"""

css_path.write_text(css, encoding="utf-8")

print("CONNECT Day 1 frontend integration applied.")
