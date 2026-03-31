import { useState, useEffect } from 'react'
import { Video, Smartphone, Settings, Play, Loader, FileText, CheckCircle, XCircle, ChevronRight, Download } from 'lucide-react'
import './index.css'

function App() {
  const [url, setUrl] = useState('')
  const [cropMode, setCropMode] = useState('auto_track')
  const [useSubtitle, setUseSubtitle] = useState(false)
  const [addEducationIntro, setAddEducationIntro] = useState(false)
  const [hookLanguage, setHookLanguage] = useState('en')
  const [subtitleLanguage, setSubtitleLanguage] = useState('mixed')
  const [whisperModel, setWhisperModel] = useState('tiny')

  // App Phase: 'input', 'analyzing', 'select', 'processing', 'completed', 'error'
  const [phase, setPhase] = useState('input')
  const [message, setMessage] = useState('')

  // Data
  const [availableSegments, setAvailableSegments] = useState([])
  const [selectedIndices, setSelectedIndices] = useState(new Set())
  const [taskId, setTaskId] = useState(null)
  const [generatedClips, setGeneratedClips] = useState([])
  const [uploadStatus, setUploadStatus] = useState({})
  const [uploadVisibility, setUploadVisibility] = useState({})

  const formatTime = (seconds) => {
    const m = Math.floor(seconds / 60)
    const s = Math.floor(seconds % 60)
    return `${m}:${s.toString().padStart(2, '0')}`
  }

  const handleYoutubeUpload = async (vidUrl, title, caption) => {
    setUploadStatus(prev => ({...prev, [vidUrl]: 'uploading'}))
    try {
      const response = await fetch('http://localhost:8000/api/upload_youtube', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          video_path: vidUrl,
          title: title || 'Awesome Viral Short',
          description: caption || '#shorts #viral',
          visibility: uploadVisibility[vidUrl] || 'private'
        })
      })
      const data = await response.json()
      if(response.ok) {
        setUploadStatus(prev => ({...prev, [vidUrl]: data.link}))
      } else {
        alert("Upload failed: " + data.detail)
        setUploadStatus(prev => ({...prev, [vidUrl]: 'failed'}))
      }
    } catch(err) {
      alert("Error uploading: " + err)
      setUploadStatus(prev => ({...prev, [vidUrl]: 'failed'}))
    }
  }

  const handleAnalyze = async (e) => {
    e.preventDefault()
    setPhase('analyzing')
    setMessage('Locating high-engagement moments internally (may take 10s)...')

    try {
      const res = await fetch('http://localhost:8000/api/analyze', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ link: url })
      })
      const data = await res.json()

      if (!res.ok) throw new Error(data.detail || 'Failed to analyze')

      setAvailableSegments(data.segments)
      // Auto-select first 3 segments to be helpful
      setSelectedIndices(new Set(data.segments.slice(0, 3).map((_, i) => i)))
      setPhase('select')
    } catch (err) {
      console.error(err)
      setPhase('error')
      setMessage(err.message || 'Failed to connect to backend server.')
    }
  }

  const handleProcess = async () => {
    setPhase('processing')
    setMessage('Initializing clipping engines...')
    setGeneratedClips([])

    const segmentsToProcess = availableSegments.filter((_, i) => selectedIndices.has(i))

    try {
      const res = await fetch('http://localhost:8000/api/process', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          link: url,
          segments: segmentsToProcess,
          crop_mode: cropMode,
          use_subtitle: useSubtitle,
          subtitle_language: subtitleLanguage,
          whisper_model: whisperModel,
          add_education_intro: addEducationIntro,
          hook_language: hookLanguage
        })
      })
      const data = await res.json()
      setTaskId(data.task_id)
    } catch (err) {
      console.error(err)
      setPhase('error')
      setMessage('Failed to start processing job.')
    }
  }

  const toggleSelection = (index) => {
    const newKeys = new Set(selectedIndices)
    if (newKeys.has(index)) newKeys.delete(index)
    else newKeys.add(index)
    setSelectedIndices(newKeys)
  }

  useEffect(() => {
    let interval;
    if (taskId && phase === 'processing') {
      interval = setInterval(async () => {
        try {
          const res = await fetch(`http://localhost:8000/api/status/${taskId}`)
          if (res.ok) {
            const data = await res.json()
            if (data.status === 'completed') {
              setPhase('completed')
              setGeneratedClips(data.clips || [])
            } else if (data.status === 'error') {
              setPhase('error')
              setMessage(data.message)
            } else {
              setMessage(data.message)
              if (data.clips) {
                setGeneratedClips(data.clips)
              }
            }
          }
        } catch (err) {
          console.error(err)
        }
      }, 2000)
    }
    return () => clearInterval(interval)
  }, [taskId, phase])

  return (
    <div className="app-container">
      <div className="blob blob-1"></div>
      <div className="blob blob-2"></div>

      <main className="dashboard z-10 w-full" style={{ maxWidth: '1400px' }}>
        <header className="header">
          <div className="logo">
            <Video size={28} className="text-primary" />
            <h1>Clipper <span className="text-primary">AI</span></h1>
          </div>
          <p className="subtitle">Identify viral spikes and auto-frame them perfectly.</p>
        </header>

        <div className="content-grid" style={{ gridTemplateColumns: 'minmax(400px, 1fr) 2fr' }}>

          {/* Left Panel: Settings */}
          <div className="glass-panel">
            <h2 className="panel-title"><Settings size={20} /> Target Engine</h2>

            <form onSubmit={handleAnalyze} className="clip-form">
              <div className="form-group">
                <label>YouTube Link</label>
                <input
                  type="url"
                  required
                  placeholder="https://youtu.be/..."
                  value={url}
                  onChange={(e) => setUrl(e.target.value)}
                  className="input-field"
                  disabled={phase !== 'input' && phase !== 'error'}
                />
              </div>

              {/* Crop Mechanics */}
              <div className="form-group">
                <label>Crop Mechanic</label>
                <div className="grid-2">
                  <label className={`radio-card ${cropMode === 'default' ? 'active' : ''}`}>
                    <input type="radio" value="default" checked={cropMode === 'default'} onChange={(e) => setCropMode(e.target.value)} />
                    <Smartphone size={24} />
                    <span>Center</span>
                  </label>
                  <label className={`radio-card ${cropMode === 'auto_track' ? 'active' : ''}`}>
                    <input type="radio" value="auto_track" checked={cropMode === 'auto_track'} onChange={(e) => setCropMode(e.target.value)} />
                    <div className="badge">AI</div>
                    <Smartphone size={24} />
                    <span>Auto-Track</span>
                  </label>
                  <label className={`radio-card ${cropMode === 'split_left' ? 'active' : ''}`}>
                    <input type="radio" value="split_left" checked={cropMode === 'split_left'} onChange={(e) => setCropMode(e.target.value)} />
                    <div className="split-icon" />
                    <span>Split (L)</span>
                  </label>
                  <label className={`radio-card ${cropMode === 'split_right' ? 'active' : ''}`}>
                    <input type="radio" value="split_right" checked={cropMode === 'split_right'} onChange={(e) => setCropMode(e.target.value)} />
                    <div className="split-icon" />
                    <span>Split (R)</span>
                  </label>
                </div>
              </div>

              {/* Add-on Features */}
              <div className="form-group">
                <label className="toggle-container" style={{ marginBottom: addEducationIntro ? '1rem' : '1rem' }}>
                  <div className="toggle-text">
                    <Video size={20} />
                    <span>AI Avatar Educational Hook</span>
                  </div>
                  <input type="checkbox" checked={addEducationIntro} onChange={(e) => setAddEducationIntro(e.target.checked)} />
                  <span className="slider"></span>
                </label>

                {addEducationIntro && (
                  <div className="grid-2 mb-4" style={{ animation: 'fade-in 0.3s' }}>
                    <div>
                      <label>Hook Language</label>
                      <select value={hookLanguage} onChange={(e) => setHookLanguage(e.target.value)} className="input-field" style={{ marginBottom: '1rem' }}>
                        <option value="en">English</option>
                        <option value="id">Indonesian</option>
                      </select>
                    </div>
                  </div>
                )}

                <label className="toggle-container" style={{ marginBottom: useSubtitle ? '1rem' : '0' }}>
                  <div className="toggle-text">
                    <FileText size={20} />
                    <span>Burn AI Subtitles</span>
                  </div>
                  <input type="checkbox" checked={useSubtitle} onChange={(e) => setUseSubtitle(e.target.checked)} />
                  <span className="slider"></span>
                </label>

                {useSubtitle && (
                  <div className="grid-2" style={{ animation: 'fade-in 0.3s' }}>
                    <div>
                      <label>Language</label>
                      <select value={subtitleLanguage} onChange={(e) => setSubtitleLanguage(e.target.value)} className="input-field">
                        <option value="mixed">Mixed (ID/EN) Auto</option>
                        <option value="id">Indonesian Only</option>
                        <option value="en">English Only</option>
                      </select>
                    </div>
                    <div>
                      <label>AI Model</label>
                      <select value={whisperModel} onChange={(e) => setWhisperModel(e.target.value)} className="input-field">
                        <option value="tiny">Tiny (Fast)</option>
                        <option value="small">Small (Good)</option>
                        <option value="medium">Medium</option>
                        <option value="large-v3">Large v3 (Best)</option>
                      </select>
                    </div>
                  </div>
                )}
              </div>

              {/* Action Buttons based on Phase */}
              {phase === 'input' && (
                <button type="submit" className="generate-btn">
                  <ChevronRight size={20} /> Scan For Heatmap
                </button>
              )}
              {phase === 'analyzing' && (
                <button type="button" disabled className="generate-btn">
                  <Loader className="spinner" size={20} /> Analyzing Source...
                </button>
              )}
              {phase === 'select' && (
                <button type="button" onClick={handleProcess} className="generate-btn" disabled={selectedIndices.size === 0}>
                  <Play size={20} fill="currentColor" /> Generate {selectedIndices.size} Clip(s)
                </button>
              )}
              {phase === 'processing' && (
                <button type="button" disabled className="generate-btn">
                  <Loader className="spinner" size={20} /> Generating Batch...
                </button>
              )}
              {(phase === 'error' || phase === 'completed') && (
                <button type="button" onClick={() => { setPhase('input'); setAvailableSegments([]); setGeneratedClips([]); }} className="generate-btn bg-error">
                  Reset & Start Over
                </button>
              )}
            </form>
          </div>

          {/* Right Panel: Selection & Results */}
          <div className="glass-panel preview-panel items-start w-full">
            <h2 className="panel-title w-full m-0">Studio Output</h2>

            {phase === 'input' && (
              <div className="w-full flex flex-col items-center justify-center p-12 text-center text-muted">
                <Smartphone size={64} className="mb-4 opacity-50" />
                <h3>Enter a URL to discover viral moments</h3>
              </div>
            )}

            {(phase === 'analyzing' || phase === 'processing') && (
              <div className="w-full flex flex-col items-center justify-center p-12 text-center">
                <div className="pulse-ring"></div>
                <h3 className="status-text">{message}</h3>
              </div>
            )}

            {phase === 'error' && (
              <div className="w-full flex flex-col items-center justify-center p-12 text-center" style={{ color: 'var(--error)' }}>
                <XCircle size={64} className="mb-4 opacity-80" />
                <h3 className="mb-2">Request Failed</h3>
                <p>{message}</p>
              </div>
            )}

            {/* Stage 1: Segment Selection */}
            {phase === 'select' && (
              <div className="w-full">
                <div className="flex justify-between items-center mb-4 mt-2">
                  <h3>Discovered {availableSegments.length} Replay Spikes</h3>
                  <span className="text-muted text-sm">{selectedIndices.size} Selected</span>
                </div>

                <div className="segments-list">
                  {availableSegments.map((seg, i) => (
                    <div
                      key={i}
                      className={`segment-item ${selectedIndices.has(i) ? 'selected' : ''}`}
                      onClick={() => toggleSelection(i)}
                    >
                      <div className="segment-left">
                        <div className="checkbox-ring">
                          {selectedIndices.has(i) && <div className="checkbox-dot" />}
                        </div>
                        <div className="segment-info">
                          <h4>Clip {i + 1}</h4>
                          <span className="time-badge">{formatTime(seg.start)} - {formatTime(seg.start + seg.duration)}</span>
                        </div>
                      </div>
                      <div className="segment-right">
                        <div className="score-meter">
                          <div className="score-fill" style={{ width: `${Math.min(seg.score * 100, 100)}%` }} />
                        </div>
                        <span className="score-text">{Math.round(seg.score * 100)}% Viral Score</span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Stage 2: Generated Clips */}
            {(phase === 'processing' || phase === 'completed') && generatedClips.length > 0 && (
              <div className="w-full mt-4">
                <div className="flex items-center mb-4 gap-2">
                  <CheckCircle size={20} color="var(--success)" />
                  <h3 className="text-success">Generated Clips ({generatedClips.length})</h3>
                </div>
                <div className="clips-grid">
                  {generatedClips.map((clipObj, i) => {
                    const isObj = typeof clipObj === 'object';
                    const vidUrl = isObj ? clipObj.video : clipObj;
                    const title = isObj ? clipObj.title : `Clip ${i + 1}`;
                    const caption = isObj ? clipObj.caption : '';
                    return (
                      <div className="clip-card" key={i} style={{ display: 'flex', flexDirection: 'column' }}>
                        <div className="video-wrapper">
                          <video src={`http://localhost:8000${vidUrl}`} controls preload="none" className="result-video" />
                        </div>
                        {isObj && (
                          <div className="metadata-container" style={{ padding: '0.75rem', fontSize: '0.85rem', background: 'rgba(255,255,255,0.03)', borderBottom: '1px solid rgba(255,255,255,0.05)' }}>
                            <strong style={{ display: 'block', marginBottom: '0.5rem', color: '#fff' }}>{title}</strong>
                            <p style={{ color: '#aaa', margin: 0, whiteSpace: 'pre-wrap', lineHeight: '1.4' }}>{caption}</p>
                          </div>
                        )}
                        <a href={`http://localhost:8000${vidUrl}`} download className="download-btn-small" style={{ marginTop: 'auto', borderRadius: '0', borderBottom: '1px solid rgba(255,255,255,0.05)' }}>
                          <Download size={16} /> Download Video
                        </a>
                        <select 
                          value={uploadVisibility[vidUrl] || 'private'}
                          onChange={(e) => setUploadVisibility(prev => ({...prev, [vidUrl]: e.target.value}))}
                          disabled={uploadStatus[vidUrl] === 'uploading' || uploadStatus[vidUrl]?.startsWith('http')}
                          style={{
                            background: 'rgba(255,255,255,0.05)', color: '#fff', border: 'none', padding: '0.6rem',
                            borderRadius: '0', outline: 'none', fontSize: '0.9rem', cursor: 'pointer',
                            textAlign: 'center', appearance: 'auto', borderBottom: '1px solid rgba(255,255,255,0.05)'
                          }}
                        >
                          <option value="private">🔒 Private (Draft)</option>
                          <option value="unlisted">🔗 Unlisted</option>
                          <option value="public">🌍 Public (Live!)</option>
                        </select>
                        <button 
                          onClick={() => handleYoutubeUpload(vidUrl, title, caption)}
                          disabled={uploadStatus[vidUrl] === 'uploading' || uploadStatus[vidUrl]?.startsWith('http')}
                          style={{
                            background: uploadStatus[vidUrl] === 'failed' ? '#8a2be2' : '#ff0000', 
                            color: '#fff', border: 'none', padding: '0.75rem', 
                            display: 'flex', alignItems: 'center', justifyContent: 'center', 
                            gap: '0.5rem', cursor: 'pointer', borderRadius: '0 0 12px 12px', fontWeight: 'bold'
                          }}>
                          {uploadStatus[vidUrl] === 'uploading' ? <><Loader size={16} className="spin-anim" /> Uploading (Takes ~30s)...</> :
                           uploadStatus[vidUrl]?.startsWith('http') ? <><CheckCircle size={16}/> Live on YouTube</> :
                           <>🚀 Upload to YouTube Shorts</>}
                        </button>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

          </div>

        </div>
      </main>
    </div>
  )
}

export default App
