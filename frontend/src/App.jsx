import { useState, useEffect } from 'react'
import { Video, Smartphone, Settings, Play, Loader, FileText, CheckCircle, XCircle } from 'lucide-react'
import './index.css'

function App() {
  const [url, setUrl] = useState('')
  const [cropMode, setCropMode] = useState('auto_track')
  const [useSubtitle, setUseSubtitle] = useState(false)
  const [subtitleLanguage, setSubtitleLanguage] = useState('mixed')
  const [whisperModel, setWhisperModel] = useState('tiny')
  
  const [taskId, setTaskId] = useState(null)
  const [status, setStatus] = useState(null)
  const [message, setMessage] = useState('')
  const [videoUrl, setVideoUrl] = useState(null)

  const handleSubmit = async (e) => {
    e.preventDefault()
    setStatus('starting')
    setMessage('Waking up the backend...')
    setVideoUrl(null)
    
    try {
      const res = await fetch('http://localhost:8000/api/process', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ 
          link: url, 
          crop_mode: cropMode, 
          use_subtitle: useSubtitle,
          subtitle_language: subtitleLanguage,
          whisper_model: whisperModel
        })
      })
      const data = await res.json()
      setTaskId(data.task_id)
    } catch(err) {
      console.error(err)
      setStatus('error')
      setMessage('Failed to connect to backend server.')
    }
  }

  useEffect(() => {
    let interval;
    if (taskId && status !== 'completed' && status !== 'error') {
      interval = setInterval(async () => {
        try {
          const res = await fetch(`http://localhost:8000/api/status/${taskId}`)
          if (res.ok) {
            const data = await res.json()
            setStatus(data.status)
            setMessage(data.message)
            if (data.video_url) setVideoUrl(`http://localhost:8000${data.video_url}`)
          }
        } catch(err) {
          console.error(err)
        }
      }, 2000)
    }
    return () => clearInterval(interval)
  }, [taskId, status])

  return (
    <div className="app-container">
      <div className="blob blob-1"></div>
      <div className="blob blob-2"></div>
      
      <main className="dashboard z-10">
        <header className="header">
          <div className="logo">
            <Video size={28} className="text-primary" />
            <h1>Clipper <span className="text-primary">AI</span></h1>
          </div>
          <p className="subtitle">Transform YouTube videos into viral Shorts instantly.</p>
        </header>

        <div className="content-grid">
          {/* Configuration Panel */}
          <div className="glass-panel col-span-1">
            <h2 className="panel-title"><Settings size={20}/> Configuration</h2>
            <form onSubmit={handleSubmit} className="clip-form">
              
              <div className="form-group">
                <label>YouTube Link</label>
                <input 
                  type="url" 
                  required 
                  placeholder="https://youtu.be/..." 
                  value={url}
                  onChange={(e) => setUrl(e.target.value)}
                  className="input-field"
                />
              </div>

              <div className="form-group">
                <label>Crop Mode</label>
                <div className="grid-2">
                  <label className={`radio-card ${cropMode === 'default' ? 'active' : ''}`}>
                    <input type="radio" value="default" checked={cropMode==='default'} onChange={(e)=>setCropMode(e.target.value)} />
                    <Smartphone size={24}/>
                    <span>Center</span>
                  </label>
                  <label className={`radio-card ${cropMode === 'auto_track' ? 'active' : ''}`}>
                    <input type="radio" value="auto_track" checked={cropMode==='auto_track'} onChange={(e)=>setCropMode(e.target.value)} />
                    <div className="badge">AI</div>
                    <Smartphone size={24}/>
                    <span>Auto-Track</span>
                  </label>
                  <label className={`radio-card ${cropMode === 'split_left' ? 'active' : ''}`}>
                    <input type="radio" value="split_left" checked={cropMode==='split_left'} onChange={(e)=>setCropMode(e.target.value)} />
                    <div className="split-icon"/>
                    <span>Split (L)</span>
                  </label>
                  <label className={`radio-card ${cropMode === 'split_right' ? 'active' : ''}`}>
                    <input type="radio" value="split_right" checked={cropMode==='split_right'} onChange={(e)=>setCropMode(e.target.value)} />
                    <div className="split-icon"/>
                    <span>Split (R)</span>
                  </label>
                </div>
              </div>

              <div className="form-group">
                <label className="toggle-container" style={{ marginBottom: useSubtitle ? '1rem' : '0' }}>
                  <div className="toggle-text">
                    <FileText size={20}/>
                    <span>Burn AI Subtitles</span>
                  </div>
                  <input type="checkbox" checked={useSubtitle} onChange={(e)=>setUseSubtitle(e.target.checked)} />
                  <span className="slider"></span>
                </label>
                
                {useSubtitle && (
                  <div className="grid-2" style={{ animation: 'fade-in 0.3s' }}>
                    <div>
                      <label>Language</label>
                      <select 
                        value={subtitleLanguage} 
                        onChange={(e) => setSubtitleLanguage(e.target.value)} 
                        className="input-field"
                      >
                        <option value="mixed">Mixed (ID/EN) Auto-Detect</option>
                        <option value="id">Force Indonesian</option>
                        <option value="en">Force English</option>
                      </select>
                    </div>
                    <div>
                      <label>AI Model</label>
                      <select 
                        value={whisperModel} 
                        onChange={(e) => setWhisperModel(e.target.value)} 
                        className="input-field"
                      >
                        <option value="tiny">Tiny (Fastest)</option>
                        <option value="base">Base</option>
                        <option value="small">Small (Good accuracy)</option>
                        <option value="medium">Medium</option>
                        <option value="large-v3">Large v3 (Best)</option>
                      </select>
                    </div>
                  </div>
                )}
              </div>

              <button type="submit" className="generate-btn" disabled={status === 'processing' || status === 'starting'}>
                {status === 'processing' || status === 'starting' ? (
                  <><Loader className="spinner" size={20}/> Processing...</>
                ) : (
                  <><Play size={20} fill="currentColor"/> Generate Clip</>
                )}
              </button>
            </form>
          </div>

          {/* Result Panel */}
          <div className="glass-panel preview-panel col-span-1">
            <h2 className="panel-title">Preview Output</h2>
            
            {!status && (
              <div className="empty-state">
                <Smartphone size={48} className="empty-icon"/>
                <p>Your viral clip will appear here</p>
              </div>
            )}

            {(status === 'starting' || status === 'processing') && (
              <div className="processing-state">
                <div className="pulse-ring"></div>
                <h3 className="status-text">{message}</h3>
                <p className="status-sub">Please do not close this window</p>
              </div>
            )}

            {status === 'error' && (
              <div className="error-state">
                <XCircle size={48} className="error-icon"/>
                <h3>Generation Failed</h3>
                <p>{message}</p>
                <button className="reset-btn" onClick={() => setStatus(null)}>Try Again</button>
              </div>
            )}

            {status === 'completed' && videoUrl && (
              <div className="success-state">
                <div className="success-header">
                  <CheckCircle size={24} className="success-icon"/>
                  <h3>{message}</h3>
                </div>
                <div className="video-container">
                  <video src={videoUrl} controls autoPlay loop className="result-video" />
                </div>
                <a href={videoUrl} download className="download-btn">Download Final Video</a>
              </div>
            )}
          </div>

        </div>
      </main>
    </div>
  )
}

export default App
