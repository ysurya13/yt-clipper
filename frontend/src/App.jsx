import { useState, useEffect } from 'react'
import { Video, Smartphone, Settings, Play, Loader, FileText, CheckCircle, XCircle, ChevronRight, Download, History, Trash2, Calendar, Search, ExternalLink, Clock, X, RefreshCw } from 'lucide-react'
import './index.css'

function App() {
  const [url, setUrl] = useState('')
  const [cropMode, setCropMode] = useState('auto_track')
  const [useSubtitle, setUseSubtitle] = useState(false)
  const [addEducationIntro, setAddEducationIntro] = useState(false)
  const [hookLanguage, setHookLanguage] = useState('en')
  const [subtitleLanguage, setSubtitleLanguage] = useState('mixed')
  const [whisperModel, setWhisperModel] = useState('tiny')

  const [phase, setPhase] = useState('input')
  const [view, setView] = useState('studio') // 'studio', 'history', 'accounts'
  const [history, setHistory] = useState([])
  const [loadingHistory, setLoadingHistory] = useState(false)
  const [message, setMessage] = useState('')
  const [availableSegments, setAvailableSegments] = useState([])
  const [isFallback, setIsFallback] = useState(false)
  const [fallbackType, setFallbackType] = useState(null)
  const [selectedIndices, setSelectedIndices] = useState(new Set())
  const [taskId, setTaskId] = useState(null)
  const [generatedClips, setGeneratedClips] = useState([])
  const [uploadStatus, setUploadStatus] = useState({})
  const [instagramStatus, setInstagramStatus] = useState({})
  const [uploadVisibility, setUploadVisibility] = useState({})
  const [downloading, setDownloading] = useState({})
  
  // Account Sets State
  const [accountSets, setAccountSets] = useState([])
  const [selectedNiche, setSelectedNiche] = useState('')
  const [newNiche, setNewNiche] = useState({ id: '', user: '', pass: '', file: null })
  const [accountLoading, setAccountLoading] = useState(false)
  
  // Instagram Challenge State
  const [igChallengeNiche, setIgChallengeNiche] = useState(null)
  const [igCode, setIgCode] = useState('')
  const [igChoice, setIgChoice] = useState('0') // '0': Email, '1': SMS
  const [igResolving, setIgResolving] = useState(false)
  
  // Video Preview State
  const [previewVideoUrl, setPreviewVideoUrl] = useState(null)
  const [previewVideoTitle, setPreviewVideoTitle] = useState('')

  const formatTime = (seconds) => {
    const m = Math.floor(seconds / 60)
    const s = Math.floor(seconds % 60)
    return `${m}:${s.toString().padStart(2, '0')}`
  }

  const handleYoutubeUpload = async (vidUrl, title, caption) => {
    setUploadStatus(prev => ({ ...prev, [vidUrl]: 'uploading' }))
    try {
      const response = await fetch('http://localhost:8000/api/upload_youtube', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          video_path: vidUrl,
          title: title || 'Awesome Viral Short',
          description: caption || '#shorts #viral',
          visibility: uploadVisibility[vidUrl] || 'private',
          management_id: selectedNiche || null
        })
      })
      const data = await response.json()
      if (response.ok) {
        setUploadStatus(prev => ({ ...prev, [vidUrl]: data.link }))
        // Sync local history state
        setHistory(prev => prev.map(h => 
          (`/clips/${h.clip_filename}` === vidUrl) 
          ? { ...h, upload_link: data.link } 
          : h
        ))
      } else {
        alert('Upload failed: ' + data.detail)
        setUploadStatus(prev => ({ ...prev, [vidUrl]: 'failed' }))
      }
    } catch (err) {
      alert('Error uploading: ' + err)
      setUploadStatus(prev => ({ ...prev, [vidUrl]: 'failed' }))
    }
  }

  const handleInstagramUpload = async (vidUrl, title, caption) => {
    setInstagramStatus(prev => ({ ...prev, [vidUrl]: 'uploading' }))
    try {
      const response = await fetch('http://localhost:8000/api/upload_instagram', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          video_path: vidUrl,
          title: title || 'Viral Reel',
          description: caption || '#reels #viral',
          management_id: selectedNiche || null
        })
      })
      const data = await response.json()
      if (response.ok) {
        setInstagramStatus(prev => ({ ...prev, [vidUrl]: 'success' }))
        // Sync local history state
        setHistory(prev => prev.map(h => 
          (`/clips/${h.clip_filename}` === vidUrl) 
          ? { ...h, upload_link_ig: data.media_id } 
          : h
        ))
      } else {
        if (response.status === 401 || data.detail === 'Challenge required') {
          alert('Instagram verification required! Please check the prompt to continue.')
          setIgChallengeNiche(selectedNiche || 'default')
          setInstagramStatus(prev => ({ ...prev, [vidUrl]: 'failed' }))
          return
        }
        alert('Instagram upload failed: ' + data.detail)
        setInstagramStatus(prev => ({ ...prev, [vidUrl]: 'failed' }))
      }
    } catch (err) {
      alert('Error uploading to Instagram: ' + err)
      setInstagramStatus(prev => ({ ...prev, [vidUrl]: 'failed' }))
    }
  }

  const handleDownload = async (vidUrl, title) => {
    const filename = vidUrl.split('/').pop() || 'clip.mp4'
    setDownloading(prev => ({ ...prev, [vidUrl]: true }))
    try {
      const res = await fetch(`http://localhost:8000${vidUrl}`)
      if (!res.ok) throw new Error('Network error')
      const blob = await res.blob()

      // Use File System Access API for a native "Save As" dialog (Chrome/Edge)
      if (window.showSaveFilePicker) {
        try {
          const fileHandle = await window.showSaveFilePicker({
            suggestedName: filename,
            types: [{ description: 'MP4 Video', accept: { 'video/mp4': ['.mp4'] } }],
          })
          const writable = await fileHandle.createWritable()
          await writable.write(blob)
          await writable.close()
          return // success — done
        } catch (pickerErr) {
          // User cancelled the dialog — don't show error, just stop
          if (pickerErr.name === 'AbortError') return
          // Any other error: fall through to classic download
        }
      }

      // Fallback: silent download to default Downloads folder (Firefox/Safari)
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = filename
      document.body.appendChild(a)
      a.click()
      document.body.removeChild(a)
      URL.revokeObjectURL(url)
    } catch (err) {
      alert('Download failed: ' + err.message)
    } finally {
      setDownloading(prev => ({ ...prev, [vidUrl]: false }))
    }
  }

  const openPreview = (url, title) => {
    setPreviewVideoUrl(url)
    setPreviewVideoTitle(title || 'Video Preview')
  }

  const closePreview = () => {
    setPreviewVideoUrl(null)
    setPreviewVideoTitle('')
  }
  
  const fetchHistory = async () => {
    setLoadingHistory(true)
    try {
      const res = await fetch('http://localhost:8000/api/history')
      if (res.ok) {
        const data = await res.json()
        setHistory(data)
      }
    } catch (err) {
      console.error("Failed to fetch history:", err)
    } finally {
      setLoadingHistory(false)
    }
  }

  const handleDeleteHistory = async (id) => {
    if (!confirm('Are you sure you want to delete this clip and its file?')) return
    try {
      const res = await fetch(`http://localhost:8000/api/history/${id}`, { method: 'DELETE' })
      if (res.ok) {
        setHistory(prev => prev.filter(item => item.id !== id))
      }
    } catch (err) {
      alert("Delete failed: " + err)
    }
  }

  const handleCleanup = async () => {
    if (!confirm('This will delete ALL data and files older than 7 days. Proceed?')) return
    try {
      const res = await fetch('http://localhost:8000/api/history/cleanup', { method: 'POST' })
      const data = await res.json()
      if (res.ok) {
        alert(`Cleanup complete! Deleted ${data.deleted_count} stale items.`)
        fetchHistory()
      }
    } catch (err) {
      alert("Cleanup failed: " + err)
    }
  }

  const fetchAccounts = async () => {
    setAccountLoading(true)
    try {
      const res = await fetch('http://localhost:8000/api/accounts')
      if (res.ok) {
        const data = await res.json()
        setAccountSets(data)
        if (data.length > 0 && !selectedNiche) {
          setSelectedNiche(data[0].management_id)
        }
      }
    } catch (err) {
      console.error("Failed to fetch accounts:", err)
    } finally {
      setAccountLoading(false)
    }
  }

  const handleAddAccount = async (e) => {
    e.preventDefault()
    const formData = new FormData()
    formData.append('management_id', newNiche.id)
    formData.append('ig_username', newNiche.user)
    formData.append('ig_password', newNiche.pass)
    if (newNiche.file) {
      formData.append('client_secret_file', newNiche.file)
    }

    try {
      const res = await fetch('http://localhost:8000/api/accounts/add', {
        method: 'POST',
        body: formData
      })
      if (res.ok) {
        setNewNiche({ id: '', user: '', pass: '', file: null })
        fetchAccounts()
        alert('Niche added successfully!')
      } else {
        const data = await res.json()
        alert('Failed: ' + data.detail)
      }
    } catch (err) {
      alert('Error: ' + err)
    }
  }

  const handleConnectYoutube = async (id) => {
    try {
      const res = await fetch(`http://localhost:8000/api/accounts/${id}/connect-youtube`, { method: 'POST' })
      if (res.ok) {
        alert(`YouTube authentication triggered for ${id}. Please check your browser.`)
        fetchAccounts()
      } else {
        const data = await res.json()
        alert('Failed: ' + data.detail)
      }
    } catch (err) {
      alert('Error: ' + err)
    }
  }

  const handleIgChallengeInit = async (id, choice = '0') => {
    setIgChallengeNiche(id)
    try {
      const res = await fetch(`http://localhost:8000/api/accounts/${id}/challenge/init?choice=${choice}`, { method: 'POST' })
      const data = await res.json()
      if (res.ok) {
        alert(data.message)
      } else {
        alert('Error: ' + data.detail)
      }
    } catch (err) {
      alert('Error: ' + err)
    }
  }

  const handleIgChallengeResolve = async () => {
    if (igCode.length < 6) return alert("Please enter a valid 6-digit code.")
    setIgResolving(true)
    try {
      const formData = new FormData()
      formData.append('code', igCode)
      const res = await fetch(`http://localhost:8000/api/accounts/${igChallengeNiche}/challenge/resolve`, {
        method: 'POST',
        body: formData
      })
      const data = await res.json()
      if (res.ok) {
        alert(data.message)
        setIgChallengeNiche(null)
        setIgCode('')
        fetchAccounts()
      } else {
        alert('Error: ' + data.detail)
      }
    } catch (err) {
      alert('Error: ' + err)
    } finally {
      setIgResolving(false)
    }
  }

  const handleIgReset = async (id) => {
    if (!confirm("This will clear your saved session and force a fresh login. Continue?")) return
    try {
       const res = await fetch(`http://localhost:8000/api/accounts/${id}/challenge/reset`, { method: 'POST' })
       if (res.ok) {
         const data = await res.json()
         alert(data.message)
         fetchAccounts()
       }
    } catch (err) {
       alert("Reset failed: " + err)
    }
  }

  const handleDeleteAccount = async (id) => {
    if (!confirm(`Are you sure you want to delete the niche "${id}"? This will erase all connected tokens and .env entries.`)) return
    try {
      const res = await fetch(`http://localhost:8000/api/accounts/${id}`, { method: 'DELETE' })
      if (res.ok) {
        fetchAccounts()
      }
    } catch (err) {
      alert('Delete failed: ' + err)
    }
  }

  useEffect(() => {
    fetchAccounts()
  }, [])

  useEffect(() => {
    if (view === 'history') {
      fetchHistory()
    } else if (view === 'accounts') {
      fetchAccounts()
    }
  }, [view])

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
      setIsFallback(data.is_fallback || false)
      setFallbackType(data.fallback_type || null)
      setSelectedIndices(new Set(data.segments.slice(0, 3).map((_, i) => i)))
      setPhase('select')
    } catch (err) {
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
          hook_language: hookLanguage,
          management_id: selectedNiche || null
        })
      })
      const data = await res.json()
      setTaskId(data.task_id)
    } catch (err) {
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
    let interval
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
              if (data.clips) setGeneratedClips(data.clips)
            }
          }
        } catch (err) {
          console.error(err)
        }
      }, 2000)
    }
    return () => clearInterval(interval)
  }, [taskId, phase])

  useEffect(() => {
    if (previewVideoUrl) {
      window.history.pushState({ preview: true }, '')
      const handlePopState = () => closePreview()
      window.addEventListener('popstate', handlePopState)
      return () => window.removeEventListener('popstate', handlePopState)
    }
  }, [previewVideoUrl])

  return (
    <div className="app-container flex-col">
      <div className="blob blob-1"></div>
      <div className="blob blob-2"></div>

      <header className="header z-50 w-full max-w-[1400px]">
        <div className="logo">
          <Video size={28} className="text-primary" />
          <h1>Clipper <span className="text-primary">AI</span></h1>
        </div>
        <nav className="nav-menu">
          <button className={`nav-link ${view === 'studio' ? 'active' : ''}`} onClick={() => { setView('studio'); closePreview(); }}>
            <Play size={18} /> Studio
          </button>
          <button className={`nav-link ${view === 'history' ? 'active' : ''}`} onClick={() => { setView('history'); closePreview(); }}>
            <History size={18} /> History
          </button>
          <button className={`nav-link ${view === 'accounts' ? 'active' : ''}`} onClick={() => { setView('accounts'); closePreview(); }}>
            <Settings size={18} /> Accounts
          </button>
        </nav>
      </header>

      <main className="dashboard z-10 w-full" style={{ maxWidth: '1400px' }}>

        {view === 'studio' ? (
          <>
            <p className="subtitle">Identify viral spikes and auto-frame them perfectly.</p>
            <div className="content-grid" style={{ gridTemplateColumns: 'minmax(400px, 1fr) 2fr' }}>

          {/* ── Left Panel: Settings ── */}
          <div className="glass-panel">
            <h2 className="panel-title"><Settings size={20} /> Target Engine</h2>

            <form onSubmit={handleAnalyze} className="clip-form">
              <div className="form-group">
                <label>Target Niche (Account Set)</label>
                <select 
                  className="input-field" 
                  value={selectedNiche} 
                  onChange={(e) => setSelectedNiche(e.target.value)}
                  disabled={accountSets.length === 0}
                >
                  <option value="">Default (Single Account Mode)</option>
                  {accountSets.map(acc => (
                    <option key={acc.management_id} value={acc.management_id}>
                      📁 {acc.management_id.charAt(0).toUpperCase() + acc.management_id.slice(1)}
                    </option>
                  ))}
                </select>
                {accountSets.length === 0 && <p className="text-xs text-muted mt-1">Visit Accounts tab to manage multiple niches.</p>}
              </div>

              <div className="form-group">
                <label>YouTube Link</label>
                <input
                  type="url" required
                  placeholder="https://youtu.be/..."
                  value={url}
                  onChange={(e) => setUrl(e.target.value)}
                  className="input-field"
                  disabled={phase !== 'input' && phase !== 'error'}
                />
              </div>

              <div className="form-group">
                <label>Crop Mechanic</label>
                <div className="grid-2">
                  {[
                    { value: 'default', label: 'Center', icon: <Smartphone size={24} /> },
                    { value: 'auto_track', label: 'Auto-Track', icon: <Smartphone size={24} />, badge: 'AI' },
                    { value: 'split_left', label: 'Split (L)', icon: <div className="split-icon" /> },
                    { value: 'split_right', label: 'Split (R)', icon: <div className="split-icon" /> },
                  ].map(({ value, label, icon, badge }) => (
                    <label key={value} className={`radio-card ${cropMode === value ? 'active' : ''}`}>
                      <input type="radio" value={value} checked={cropMode === value} onChange={(e) => setCropMode(e.target.value)} />
                      {badge && <div className="badge">{badge}</div>}
                      {icon}
                      <span>{label}</span>
                    </label>
                  ))}
                </div>
              </div>

              <div className="form-group">
                <label className="toggle-container" style={{ marginBottom: '1rem' }}>
                  <div className="toggle-text"><Video size={20} /><span>AI Avatar Educational Hook</span></div>
                  <input type="checkbox" checked={addEducationIntro} onChange={(e) => setAddEducationIntro(e.target.checked)} />
                  <span className="slider"></span>
                </label>
                {addEducationIntro && (
                  <div className="grid-2 mb-4">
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
                  <div className="toggle-text"><FileText size={20} /><span>Burn AI Subtitles</span></div>
                  <input type="checkbox" checked={useSubtitle} onChange={(e) => setUseSubtitle(e.target.checked)} />
                  <span className="slider"></span>
                </label>
                {useSubtitle && (
                  <div className="grid-2">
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

              {phase === 'input' && <button type="submit" className="generate-btn"><ChevronRight size={20} /> Scan For Heatmap</button>}
              {phase === 'analyzing' && <button type="button" disabled className="generate-btn"><Loader className="spinner" size={20} /> Analyzing Source...</button>}
              {phase === 'select' && <button type="button" onClick={handleProcess} className="generate-btn" disabled={selectedIndices.size === 0}><Play size={20} fill="currentColor" /> Generate {selectedIndices.size} Clip(s)</button>}
              {phase === 'processing' && <button type="button" disabled className="generate-btn"><Loader className="spinner" size={20} /> Generating Batch...</button>}
              {(phase === 'error' || phase === 'completed') && (
                <button type="button" onClick={() => { setPhase('input'); setAvailableSegments([]); setGeneratedClips([]) }} className="generate-btn bg-error">
                  Reset &amp; Start Over
                </button>
              )}
            </form>
          </div>

          {/* ── Right Panel ── */}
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

            {phase === 'select' && (
              <div className="w-full">
                <div className="flex justify-between items-center mb-4 mt-2">
                  <div className="flex flex-col">
                    <h3 className="m-0">
                      {isFallback ? `Identified ${availableSegments.length} Segments` : `Discovered ${availableSegments.length} Replay Spikes`}
                    </h3>
                    {isFallback && (
                      <span className="text-xs text-amber-500 font-medium">
                        ⚠️ No heatmap data found. Using {fallbackType || 'AI fallback'} instead.
                      </span>
                    )}
                  </div>
                  <span className="text-muted text-sm">{selectedIndices.size} Selected</span>
                </div>
                <div className="segments-list">
                  {availableSegments.map((seg, i) => (
                    <div key={i} className={`segment-item ${selectedIndices.has(i) ? 'selected' : ''}`} onClick={() => toggleSelection(i)}>
                      <div className="segment-left">
                        <div className="checkbox-ring">{selectedIndices.has(i) && <div className="checkbox-dot" />}</div>
                        <div className="segment-info">
                          <h4>Clip {i + 1}</h4>
                          <span className="time-badge">{formatTime(seg.start)} - {formatTime(seg.start + seg.duration)}</span>
                        </div>
                      </div>
                      <div className="segment-right">
                        <div className="score-meter"><div className="score-fill" style={{ width: `${Math.min(seg.score * 100, 100)}%` }} /></div>
                        <span className="score-text">{Math.round(seg.score * 100)}% Viral Score</span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* ── Clips Table ── */}
            {(phase === 'processing' || phase === 'completed') && generatedClips.length > 0 && (
              <div className="w-full mt-4">
                <div className="flex items-center mb-4 gap-2">
                  <CheckCircle size={20} color="var(--success)" />
                  <h3 className="text-success">Generated Clips ({generatedClips.length})</h3>
                </div>

                <div className="clips-table-wrapper">
                  <table className="clips-table">
                    <thead>
                      <tr>
                        <th>Preview</th>
                        <th>Title</th>
                        <th>Caption</th>
                        <th className="text-center">Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {generatedClips.map((clipObj, i) => {
                        const isObj = typeof clipObj === 'object'
                        const vidUrl = isObj ? clipObj.video : clipObj
                        const title = isObj ? clipObj.title : `Clip ${i + 1}`
                        const caption = isObj ? clipObj.caption : ''
                        const status = uploadStatus[vidUrl]
                        const isUploading = status === 'uploading'
                        const isLive = status?.startsWith('http')
                        const isFailed = status === 'failed'
                        const status_ig = instagramStatus[vidUrl]
                        const isUploadingIg = status_ig === 'uploading'
                        const isFailedIg = status_ig === 'failed'

                        return (
                          <tr key={i} className="clip-row">
                            {/* Mini video — hover to play */}
                            <td className="clip-td-video">
                              <div className="clip-thumb-wrap" onClick={(e) => { e.preventDefault(); e.stopPropagation(); openPreview(vidUrl, title); }}>
                                <video
                                  src={`http://localhost:8000${vidUrl}`}
                                  preload="metadata"
                                  className="clip-thumb-video"
                                  muted
                                  playsInline
                                  onMouseEnter={e => e.currentTarget.play()}
                                  onMouseLeave={e => { e.currentTarget.pause(); e.currentTarget.currentTime = 0 }}
                                />
                                <div className="thumb-overlay">
                                  <Play size={20} fill="white" />
                                </div>
                              </div>
                            </td>

                            {/* Title */}
                            <td className="clip-td-title">
                              {title}
                            </td>

                            {/* Caption */}
                            <td className="clip-td-caption">
                              {caption}
                            </td>

                            {/* Action Stack */}
                            <td className="clip-td-action-cell">
                              <div className="clip-td-actions-stack">
                                {/* Download */}
                                <button
                                  onClick={() => handleDownload(vidUrl, title)}
                                  disabled={downloading[vidUrl]}
                                  className="tbl-btn tbl-btn-download"
                                >
                                  {downloading[vidUrl]
                                    ? <><Loader size={13} className="spinner" /> Saving…</>
                                    : <><Download size={13} /> Download</>
                                  }
                                </button>

                                {/* Visibility */}
                                <select
                                  value={uploadVisibility[vidUrl] || 'private'}
                                  onChange={(e) => setUploadVisibility(prev => ({ ...prev, [vidUrl]: e.target.value }))}
                                  disabled={isUploading || isLive}
                                  className="tbl-select"
                                >
                                  <option value="private">🔒 Private</option>
                                  <option value="unlisted">🔗 Unlisted</option>
                                  <option value="public">🌍 Public</option>
                                </select>

                                {/* Upload / Status */}
                                {isLive ? (
                                  <a href={status} target="_blank" rel="noreferrer" className="tbl-btn tbl-btn-live">
                                    <CheckCircle size={13} /> Live ↗
                                  </a>
                                ) : (
                                  <button
                                    onClick={() => handleYoutubeUpload(vidUrl, title, caption)}
                                    disabled={isUploading}
                                    className={`tbl-btn ${isFailed ? 'tbl-btn-retry' : 'tbl-btn-upload'}`}
                                  >
                                    {isUploading
                                      ? <><Loader size={13} className="spinner" /> Uploading…</>
                                      : isFailed
                                        ? <>↺ Retry</>
                                        : <><svg width="13" height="13" viewBox="0 0 24 24" fill="currentColor"><path d="M23.5 6.2a3 3 0 0 0-2.1-2.1C19.5 3.5 12 3.5 12 3.5s-7.5 0-9.4.5A3 3 0 0 0 .5 6.2 31.3 31.3 0 0 0 0 12a31.3 31.3 0 0 0 .5 5.8 3 3 0 0 0 2.1 2.1c1.9.5 9.4.5 9.4.5s7.5 0 9.4-.5a3 3 0 0 0 2.1-2.1A31.3 31.3 0 0 0 24 12a31.3 31.3 0 0 0-.5-5.8zM9.7 15.5V8.5l6.3 3.5-6.3 3.5z"/></svg> Upload</>
                                    }
                                  </button>
                                )}
                                
                                {/* Instagram Upload */}
                                {status_ig === 'success' ? (
                                  <div className="tbl-btn tbl-btn-live">
                                    <CheckCircle size={13} /> IG Ready
                                  </div>
                                ) : (
                                  <button
                                    onClick={() => handleInstagramUpload(vidUrl, title, caption)}
                                    disabled={isUploadingIg}
                                    className={`tbl-btn ${isFailedIg ? 'tbl-btn-retry' : 'tbl-btn-instagram'}`}
                                  >
                                    {isUploadingIg
                                      ? <><Loader size={13} className="spinner" /> Posting...</>
                                      : isFailedIg
                                        ? <>↺ Retry IG</>
                                        : <><Smartphone size={13} /> Instagram</>
                                    }
                                  </button>
                                )}
                              </div>
                            </td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

          </div>
        </div>
          </>
        ) : view === 'history' ? (
          <div className="history-view glass-panel w-full mt-4">
            <div className="flex justify-between items-center mb-6">
              <div>
                <h2 className="panel-title mb-0"><History size={20} /> Clip History</h2>
                <p className="text-muted text-sm">Managed data and stale content (older than 7 days)</p>
              </div>
              <button className="cleanup-btn" onClick={handleCleanup}>
                <Clock size={16} /> Cleanup Stale Data
              </button>
            </div>

            {loadingHistory ? (
              <div className="w-full flex items-center justify-center p-20">
                <Loader className="spinner" size={48} />
              </div>
            ) : history.length === 0 ? (
              <div className="w-full flex flex-col items-center justify-center p-20 text-muted">
                <Calendar size={64} className="mb-4 opacity-50" />
                <h3>No history found. Start clipping in the Studio!</h3>
              </div>
            ) : (
              <div className="clips-table-wrapper">
                <table className="history-table clips-table">
                  <thead>
                    <tr>
                      <th>Preview</th>
                      <th>Details</th>
                      <th>Niche</th>
                      <th>Timestamp</th>
                      <th className="text-center">Status & Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {history.map((item) => {
                      const vidUrl = `/clips/${item.clip_filename}`
                      const status = uploadStatus[vidUrl]
                      const isUploading = status === 'uploading'
                      const isLive = item.upload_link || (status?.startsWith('http') ? status : null)
                      const isFailed = status === 'failed'

                      return (
                        <tr key={item.id} className="clip-row">
                          <td className="clip-td-video">
                            <div className="clip-thumb-wrap" onClick={(e) => { e.preventDefault(); e.stopPropagation(); openPreview(vidUrl, item.title); }}>
                              <video
                                src={`http://localhost:8000${vidUrl}`}
                                preload="metadata"
                                className="clip-thumb-video"
                                muted
                                playsInline
                                onMouseEnter={e => e.currentTarget.play()}
                                onMouseLeave={e => { e.currentTarget.pause(); e.currentTarget.currentTime = 0 }}
                              />
                              <div className="thumb-overlay">
                                <Play size={20} fill="white" />
                              </div>
                            </div>
                          </td>
                          <td className="clip-td-details">
                            <div className="font-bold text-lg mb-1">{item.title}</div>
                            <div className="text-muted text-sm" style={{
                              display: '-webkit-box',
                              WebkitLineClamp: 2,
                              lineClamp: 2,
                              WebkitBoxOrient: 'vertical',
                              overflow: 'hidden'
                            }}>{item.caption}</div>
                            <div className="mt-2 flex items-center gap-2">
                               <span className="source-tag">YT: {item.video_id}</span>
                            </div>
                          </td>
                          <td className="clip-td-niche text-xs font-bold text-primary">
                            {item.management_id ? (
                              <span className="source-tag bg-primary/20 border-primary/30">
                                📁 {item.management_id.toUpperCase()}
                              </span>
                            ) : (
                              <span className="text-muted italic opacity-50">Default</span>
                            )}
                          </td>
                          <td className="clip-td-time">
                            <div className="flex flex-col">
                              <span className="text-sm font-medium">{new Date(item.created_at).toLocaleDateString()}</span>
                              <span className="text-xs text-muted">{new Date(item.created_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}</span>
                            </div>
                          </td>
                          <td className="clip-td-action-cell">
                            <div className="clip-td-actions-stack">
                              {isLive ? (
                                <a href={isLive} target="_blank" rel="noreferrer" className="tbl-btn tbl-btn-live">
                                  <ExternalLink size={13} /> Live Link ↗
                                </a>
                              ) : (
                                <>
                                  <select
                                    value={uploadVisibility[vidUrl] || 'private'}
                                    onChange={(e) => setUploadVisibility(prev => ({ ...prev, [vidUrl]: e.target.value }))}
                                    disabled={isUploading}
                                    className="tbl-select"
                                  >
                                    <option value="private">🔒 Private</option>
                                    <option value="unlisted">🔗 Unlisted</option>
                                    <option value="public">🌍 Public</option>
                                  </select>
                                  <button
                                    onClick={() => handleYoutubeUpload(vidUrl, item.title, item.caption)}
                                    disabled={isUploading}
                                    className={`tbl-btn ${isFailed ? 'tbl-btn-retry' : 'tbl-btn-upload'}`}
                                  >
                                    {isUploading
                                      ? <><Loader size={13} className="spinner" /> Uploading…</>
                                      : isFailed
                                        ? <>↺ Retry</>
                                        : <><svg width="13" height="13" viewBox="0 0 24 24" fill="currentColor"><path d="M23.5 6.2a3 3 0 0 0-2.1-2.1C19.5 3.5 12 3.5 12 3.5s-7.5 0-9.4.5A3 3 0 0 0 .5 6.2 31.3 31.3 0 0 0 0 12a31.3 31.3 0 0 0 .5 5.8 3 3 0 0 0 2.1 2.1c1.9.5 9.4.5 9.4.5s7.5 0 9.4-.5a3 3 0 0 0 2.1-2.1A31.3 31.3 0 0 0 24 12a31.3 31.3 0 0 0-.5-5.8zM9.7 15.5V8.5l6.3 3.5-6.3 3.5z"/></svg> Upload</>
                                    }
                                  </button>
                                </>
                              )}

                              {/* Instagram Upload (History) */}
                              {(instagramStatus[vidUrl] === 'success' || item.upload_link_ig) ? (
                                <div className="tbl-btn tbl-btn-live">
                                  <CheckCircle size={13} /> IG Ready
                                </div>
                              ) : (
                                <button
                                  onClick={() => handleInstagramUpload(vidUrl, item.title, item.caption)}
                                  disabled={instagramStatus[vidUrl] === 'uploading'}
                                  className={`tbl-btn ${instagramStatus[vidUrl] === 'failed' ? 'tbl-btn-retry' : 'tbl-btn-instagram'}`}
                                >
                                  {instagramStatus[vidUrl] === 'uploading'
                                    ? <><Loader size={13} className="spinner" /> Posting...</>
                                    : instagramStatus[vidUrl] === 'failed'
                                      ? <>↺ Retry IG</>
                                      : <><Smartphone size={13} /> Instagram</>
                                  }
                                </button>
                              )}

                              <div className="flex gap-2 w-full mt-1">
                                <button
                                  onClick={() => handleDownload(vidUrl, item.title)}
                                  className="tbl-btn tbl-btn-download flex-1"
                                >
                                  <Download size={13} />
                                </button>
                                <button
                                  onClick={() => handleDeleteHistory(item.id)}
                                  className="tbl-btn tbl-btn-delete"
                                >
                                  <Trash2 size={13} />
                                </button>
                              </div>
                            </div>
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        ) : (
          <div className="accounts-view glass-panel w-full mt-4">
            <div className="flex justify-between items-center mb-6">
              <div>
                <h2 className="panel-title mb-0"><Settings size={20} /> Management IDs (Niches)</h2>
                <p className="text-muted text-sm">Configure multi-platform account sets for different content niches.</p>
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-8">
              {/* Add New Niche */}
              <div className="p-6 bg-white/5 rounded-xl border border-white/10">
                <h3 className="text-lg font-bold mb-4 flex items-center gap-2"><CheckCircle size={18} className="text-primary"/> Add New Account Set</h3>
                <form onSubmit={handleAddAccount} className="space-y-4">
                  <div>
                    <label className="block text-xs uppercase tracking-wider text-muted mb-1">Niche Name (e.g. news, gaming)</label>
                    <input 
                      type="text" required className="input-field" 
                      placeholder="niche-id" 
                      value={newNiche.id}
                      onChange={e => setNewNiche({...newNiche, id: e.target.value.toLowerCase().replace(/\s+/g, '-')})}
                    />
                  </div>
                  <div className="grid grid-cols-2 gap-4">
                    <div>
                      <label className="block text-xs uppercase tracking-wider text-muted mb-1">IG Username</label>
                      <input 
                        type="text" required className="input-field"
                        value={newNiche.user}
                        onChange={e => setNewNiche({...newNiche, user: e.target.value})}
                      />
                    </div>
                    <div>
                      <label className="block text-xs uppercase tracking-wider text-muted mb-1">IG Password</label>
                      <input 
                        type="password" required className="input-field"
                        value={newNiche.pass}
                        onChange={e => setNewNiche({...newNiche, pass: e.target.value})}
                      />
                    </div>
                  </div>
                  <div>
                    <label className="block text-xs uppercase tracking-wider text-muted mb-1">YouTube client_secret.json</label>
                    <input 
                      type="file" accept=".json" required className="input-field py-2" 
                      onChange={e => setNewNiche({...newNiche, file: e.target.files[0]})}
                    />
                  </div>
                  <button type="submit" className="generate-btn w-full mt-4">Create Niche Set</button>
                </form>
              </div>

              {/* Existing Niches */}
              <div className="space-y-4">
                <h3 className="text-lg font-bold mb-4">Existing Accounts</h3>
                {accountLoading ? (
                   <div className="flex justify-center p-12"><Loader className="spinner" /></div>
                ) : accountSets.length === 0 ? (
                   <p className="text-muted italic">No account sets configured yet.</p>
                ) : (
                  accountSets.map(acc => (
                    <div key={acc.management_id} className="p-4 bg-white/5 rounded-lg border border-white/10 flex justify-between items-center group">
                      <div>
                        <div className="font-bold text-lg mb-1 flex items-center gap-2">
                           <div className="w-2 h-2 rounded-full bg-primary" />
                           {acc.management_id.toUpperCase()}
                        </div>
                        <div className="flex gap-3 text-xs">
                          <span className={acc.yt_token_path ? 'text-success' : 'text-amber-400'}>
                            {acc.yt_token_path ? '✅ YouTube Connected' : '⏳ YouTube Pending'}
                          </span>
                          <span className="text-success">✅ Instagram Ready</span>
                        </div>
                      </div>
                      <div className="flex gap-2">
                         {!acc.yt_token_path && (
                           <button onClick={() => handleConnectYoutube(acc.management_id)} className="tbl-btn tbl-btn-upload">Connect YT</button>
                         )}
                         <button onClick={() => handleIgChallengeInit(acc.management_id)} className="tbl-btn tbl-btn-upload bg-orange-500/20 text-orange-400 hover:bg-orange-500/30">Fix IG</button>
                         <button onClick={() => handleIgReset(acc.management_id)} className="tbl-btn bg-white/10 text-white hover:bg-white/20 px-2" title="Reset Session"><RefreshCw size={14}/></button>
                         <button onClick={() => handleDeleteAccount(acc.management_id)} className="tbl-btn tbl-btn-delete px-3"><Trash2 size={16}/></button>
                      </div>
                    </div>
                  ))
                )}
              </div>
            </div>
          </div>
        )}
      </main>

      {/* Instagram Challenge Modal */}
      {igChallengeNiche && (
        <div className="fixed inset-0 bg-black/80 backdrop-blur-sm z-[100] flex items-center justify-center p-4">
          <div className="glass-panel max-w-md w-full p-8 border-primary/30 relative">
            <button onClick={() => setIgChallengeNiche(null)} className="absolute top-4 right-4 text-muted hover:text-white"><X size={20}/></button>
            <h2 className="panel-title mb-2 flex items-center gap-2"><CheckCircle className="text-orange-400" size={24}/> Verify Instagram</h2>
            <p className="text-muted text-sm mb-6">How do you want to receive the code for <strong>{igChallengeNiche.toUpperCase()}</strong>?</p>
            
            <div className="flex gap-4 mb-6">
              <label 
                className={`flex-1 p-3 rounded-lg border flex items-center justify-center gap-2 cursor-pointer transition-all ${igChoice === '0' ? 'bg-primary/20 border-primary shadow-[0_0_15px_rgba(var(--primary-rgb),0.3)]' : 'bg-white/5 border-white/10 hover:bg-white/10'}`}
              >
                <input 
                  type="radio" 
                  name="igChoice" 
                  value="0" 
                  checked={igChoice === '0'} 
                  onChange={() => setIgChoice('0')}
                  className="hidden"
                />
                📧 Email
              </label>
              <label 
                className={`flex-1 p-3 rounded-lg border flex items-center justify-center gap-2 cursor-pointer transition-all ${igChoice === '1' ? 'bg-primary/20 border-primary shadow-[0_0_15px_rgba(var(--primary-rgb),0.3)]' : 'bg-white/5 border-white/10 hover:bg-white/10'}`}
              >
                <input 
                  type="radio" 
                  name="igChoice" 
                  value="1" 
                  checked={igChoice === '1'} 
                  onChange={() => setIgChoice('1')}
                  className="hidden"
                />
                📱 SMS
              </label>
            </div>

            <button 
              onClick={() => handleIgChallengeInit(igChallengeNiche, igChoice)} 
              className="tbl-btn tbl-btn-upload w-full mb-6 py-3 bg-primary/20 text-primary border-primary/30"
            >
              Send Verification Code
            </button>

            <div className="form-group">
              <label className="text-xs uppercase tracking-widest text-muted mb-2 block">6-Digit Code</label>
              <input 
                 type="text" maxLength={6} placeholder="000000"
                 className="input-field text-center text-2xl tracking-[0.5em] font-mono"
                 value={igCode} onChange={e => setIgCode(e.target.value)}
              />
            </div>

            <div className="flex flex-col gap-3 mt-8">
              <button 
                onClick={handleIgChallengeResolve} 
                disabled={igResolving || igCode.length < 6}
                className="generate-btn w-full"
              >
                {igResolving ? <Loader className="spinner" size={18}/> : 'Verify & Save Session'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Video Preview Modal */}
      {previewVideoUrl && (
        <div className="modal-overlay" onClick={closePreview}>
          <div className="modal-content" onClick={e => e.stopPropagation()}>
            <div className="modal-header">
              <h3 className="modal-title font-bold text-lg">{previewVideoTitle}</h3>
              <button className="modal-close-btn" onClick={closePreview}>
                <X size={24} />
              </button>
            </div>
            <div className="modal-body">
              <video
                src={`http://localhost:8000${previewVideoUrl}`}
                controls
                autoPlay
                className="modal-video"
              />
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

export default App
