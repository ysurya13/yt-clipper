import { useState, useEffect } from 'react'
import { Video, Smartphone, Settings, Play, Loader, FileText, CheckCircle, XCircle, ChevronRight, Download, History, Trash2, Calendar, Search, ExternalLink, Clock, X, RefreshCw, Plus, Save, Edit3, Cpu, Info, Menu, Filter, Upload, Copy } from 'lucide-react'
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
  const [view, setView] = useState('studio') // 'studio', 'history', 'accounts', 'customization'
  const [themes, setThemes] = useState([])
  const [selectedThemeId, setSelectedThemeId] = useState(null)
  const [editingTheme, setEditingTheme] = useState(null) // { id, name, config }
  const [editConfig, setEditConfig] = useState({})
  const [showDeleteConfirm, setShowDeleteConfirm] = useState(false)
  const [editName, setEditName] = useState('')
  const [history, setHistory] = useState([])
  const [filteredHistory, setFilteredHistory] = useState([])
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
  const [editingNicheId, setEditingNicheId] = useState(null)
  const [nicheRenameValue, setNicheRenameValue] = useState('')

  // Instagram Challenge State
  const [igChallengeNiche, setIgChallengeNiche] = useState(null)
  const [igCode, setIgCode] = useState('')
  const [igChoice, setIgChoice] = useState('0') // '0': Email, '1': SMS
  const [igResolving, setIgResolving] = useState(false)

  // Video Preview State
  const [previewVideoUrl, setPreviewVideoUrl] = useState(null)
  const [previewVideoTitle, setPreviewVideoTitle] = useState('')

  // UI State
  const [showAddNiche, setShowAddNiche] = useState(false)
  const [geminiPrompt, setGeminiPrompt] = useState('')
  const [geminiPasteText, setGeminiPasteText] = useState('')
  const [fetchingPrompt, setFetchingPrompt] = useState(false)
  
  // History Filter States
  const [filterNiche, setFilterNiche] = useState('all')
  const [filterStatus, setFilterStatus] = useState('all')
  const [filterSearch, setFilterSearch] = useState('')
  const [showHistorySearch, setShowHistorySearch] = useState(false)
  const [showHistoryFilters, setShowHistoryFilters] = useState(true)
  const [sortBy, setSortBy] = useState('newest')

  const formatLocalTime = (utcString) => {
    if (!utcString) return { date: '-', time: '-' }
    // Convert SQLite YYYY-MM-DD HH:MM:SS to ISO YYYY-MM-DDTHH:MM:SSZ
    const isoStr = utcString.replace(' ', 'T') + 'Z'
    const date = new Date(isoStr)
    return {
      date: date.toLocaleDateString(),
      time: date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
    }
  }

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

  useEffect(() => {
    let filtered = [...history]
    
    // Niche filter
    if (filterNiche !== 'all') {
      filtered = filtered.filter(item => item.management_id === filterNiche)
    }
    
    // Status filter
    if (filterStatus !== 'all') {
      filtered = filtered.filter(item => {
        const isYtUploaded = !!item.upload_link
        const isIgUploaded = !!item.upload_link_ig
        if (filterStatus === 'yt-uploaded') return isYtUploaded
        if (filterStatus === 'yt-pending') return !isYtUploaded
        if (filterStatus === 'ig-uploaded') return isIgUploaded
        if (filterStatus === 'ig-pending') return !isIgUploaded
        return true
      })
    }
    
    // Search filter
    if (filterSearch) {
      const q = filterSearch.toLowerCase()
      filtered = filtered.filter(item => 
        item.title.toLowerCase().includes(q) || 
        item.caption.toLowerCase().includes(q)
      )
    }
    
    // Sort
    filtered.sort((a, b) => {
      const dateA = new Date(a.created_at.replace(' ', 'T') + 'Z')
      const dateB = new Date(b.created_at.replace(' ', 'T') + 'Z')
      return sortBy === 'newest' ? dateB - dateA : dateA - dateB
    })
    
    setFilteredHistory(filtered)
  }, [history, filterNiche, filterStatus, filterSearch, sortBy])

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
  
  const fetchThemes = async () => {
    try {
      const res = await fetch('http://localhost:8000/api/themes')
      if (res.ok) {
        const data = await res.json()
        setThemes(data)
        if (data.length > 0 && !selectedThemeId) {
          const defaultTheme = data.find(t => t.is_default) || data[0]
          setSelectedThemeId(defaultTheme.id)
        }
      }
    } catch (err) {
      console.error("Failed to fetch themes:", err)
    }
  }

  const handleSaveTheme = async (name, config, isDefault = 0) => {
    try {
      const res = await fetch('http://localhost:8000/api/themes', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name, config, is_default: isDefault === 1 })
      })
      if (res.ok) {
        const result = await res.json()
        await fetchThemes()
        
        // Update editing state with the real ID from database
        if (editingTheme.id === 'new' && result.id) {
           setEditingTheme({ ...editingTheme, id: result.id })
           setSelectedThemeId(result.id)
           alert('Theme created and saved!')
        } else {
           alert('Theme updated!')
        }
      }
    } catch (err) {
       alert('Failed to save theme: ' + err)
    }
  }

  const handleDeleteTheme = async (id) => {
    try {
      const res = await fetch(`http://localhost:8000/api/themes/${id}`, { method: 'DELETE' })
      if (res.ok) {
        await fetchThemes()
        if (selectedThemeId === id) setSelectedThemeId(null)
        if (editingTheme?.id === id) setEditingTheme(null)
        setShowDeleteConfirm(false)
      }
    } catch (err) {
       alert('Delete failed: ' + err)
    }
  }

  const startEditingTheme = (theme) => {
    setEditingTheme(theme)
    setEditName(theme.name)
    setEditConfig(JSON.parse(theme.config_json))
    setShowDeleteConfirm(false)
  }

  const createNewTheme = () => {
    const defaultConf = {
      titleFont: "Arial Black",
      titleColor: "#800000",
      titleBgColor: "#FFFF00",
      titleFontSize: 96,
      titleVertical: "middle",
      titleHorizontal: "center",
      subtitleFont: "Arial Black",
      subtitleStyle: "popup",
      subtitleColor: "#00FFFF",
      subtitleBgColor: "#000000",
      subtitleFontSize: 40,
      subtitleVertical: "bottom",
      subtitleHorizontal: "center",
      cropMode: "auto_track",
      hookLanguage: "en",
      subtitleLanguage: "mixed",
      whisperModel: "tiny",
      voiceId: ""
    }
    setEditingTheme({ id: 'new', name: 'New Theme', is_default: 0 })
    setEditName('New Theme')
    setEditConfig(defaultConf)
    setShowDeleteConfirm(false)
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
        setShowAddNiche(false)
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

  const handleRenameNiche = async (oldId) => {
    if (!nicheRenameValue || nicheRenameValue === oldId) {
      setEditingNicheId(null)
      return
    }
    
    // Simple validation
    const sanitized = nicheRenameValue.toLowerCase().replace(/\s+/g, '-')
    if (!sanitized) return alert("Invalid niche name.")

    try {
      const res = await fetch(`http://localhost:8000/api/accounts/${oldId}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ new_id: sanitized })
      })
      if (res.ok) {
        setEditingNicheId(null)
        fetchAccounts()
        // If the renamed niche was selected, update the selection
        if (selectedNiche === oldId) setSelectedNiche(sanitized)
        alert(`Niche renamed to ${sanitized}`)
      } else {
        const data = await res.json()
        alert('Rename failed: ' + data.detail)
      }
    } catch (err) {
      alert('Error: ' + err)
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
    fetchThemes()
  }, [])
  
  useEffect(() => {
    if (view === 'history') {
      fetchHistory()
    } else if (view === 'accounts') {
      fetchAccounts()
    } else if (view === 'studio' || view === 'customization') {
      fetchThemes()
    }
  }, [view])

  const handleAnalyze = async (e) => {
    if (e) e.preventDefault()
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

  const handleGeminiInit = async () => {
    if (!url) return alert("Please enter a YouTube link first.")
    setFetchingPrompt(true)
    try {
      // Resolve language from selected theme config
      const activeTheme = themes.find(t => t.id === selectedThemeId)
      let hookLang = 'en'
      if (activeTheme) {
        try {
          const cfg = JSON.parse(activeTheme.config_json)
          hookLang = cfg.hookLanguage || 'en'
        } catch (_) {}
      }
      const res = await fetch(`http://localhost:8000/api/gemini/prompt?link=${encodeURIComponent(url)}&language=${hookLang}`)
      const data = await res.json()
      if (res.ok) {
        setGeminiPrompt(data.prompt)
        setPhase('gemini_prompt')
      } else {
        alert(data.detail)
      }
    } catch (err) {
      alert("Error generating prompt: " + err)
    } finally {
      setFetchingPrompt(false)
    }
  }

  const handleGeminiParse = async () => {
    if (!geminiPasteText) return alert("Please paste Gemini's JSON response first.")
    setPhase('analyzing')
    setMessage('Interpreting Gemini strategic data...')
    try {
      const res = await fetch('http://localhost:8000/api/gemini/parse', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: geminiPasteText })
      })
      const data = await res.json()
      if (res.ok) {
        setAvailableSegments(data.segments)
        setIsFallback(true)
        setFallbackType('Gemini Strategy')
        setSelectedIndices(new Set(data.segments.map((_, i) => i)))
        setPhase('select')
      } else {
        setPhase('gemini_prompt')
        alert("Parse Failed: " + data.detail)
      }
    } catch (err) {
      setPhase('gemini_prompt')
      alert("Network Error: " + err)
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
          add_education_intro: addEducationIntro, // Legacy but kept for compatibility
          hook_language: hookLanguage, // Legacy
          theme_id: selectedThemeId,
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
          <button className={`nav-link ${view === 'customization' ? 'active' : ''}`} onClick={() => { setView('customization'); closePreview(); }}>
            <Settings size={18} /> Customization
          </button>
          <button className={`nav-link ${view === 'accounts' ? 'active' : ''}`} onClick={() => { setView('accounts'); closePreview(); }}>
            <Smartphone size={18} /> Accounts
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
                    <label>Select Video Theme</label>
                    <select 
                      className="input-field"
                      value={selectedThemeId || ''}
                      onChange={(e) => setSelectedThemeId(parseInt(e.target.value))}
                      disabled={themes.length === 0}
                      style={{ fontSize: '1.1rem', padding: '0.8rem', borderColor: 'var(--primary)' }}
                    >
                      {themes.map(t => (
                        <option key={t.id} value={t.id}>
                          ✨ {t.name} {t.is_default ? '(Default)' : ''}
                        </option>
                      ))}
                    </select>
                    <p className="text-xs text-muted mt-2">Themes control styles, crop mode, and voice settings. Manage them in the Customization tab.</p>
                  </div>

                  {phase === 'input' && (
                    <div className="flex gap-2">
                       <button type="submit" className="generate-btn flex-1"><ChevronRight size={20} /> Heatmap Scan</button>
                       <button type="button" onClick={handleGeminiInit} disabled={fetchingPrompt} className="generate-btn flex-1 bg-secondary">
                          {fetchingPrompt ? <Loader className="spinner" size={20} /> : <Cpu size={20} />} Gemini AI
                       </button>
                    </div>
                  )}
                  {phase === 'analyzing' && <button type="button" disabled className="generate-btn"><Loader className="spinner" size={20} /> Analyzing Source...</button>}
                  {phase === 'select' && <button type="button" onClick={handleProcess} className="generate-btn" disabled={selectedIndices.size === 0}><Play size={20} fill="currentColor" /> Generate {selectedIndices.size} Clip(s)</button>}
                  {phase === 'processing' && <button type="button" disabled className="generate-btn"><Loader className="spinner" size={20} /> Generating Batch...</button>}

                  {(phase === 'error' || phase === 'completed' || phase === 'gemini_prompt') && (
                    <button type="button" onClick={() => { setPhase('input'); setAvailableSegments([]); setGeneratedClips([]); setGeminiPasteText(''); }} className="generate-btn bg-error">
                      Reset & Start Over
                    </button>
                  )}
                </form>
              </div>

              {/* ── Right Panel: Result ── */}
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

                {phase === 'gemini_prompt' && (
                  <div className="w-full flex flex-col gap-6 animate-fade-in gemini-studio-container">
                    {/* Step 1: Copy Prompt */}
                    <div className="gemini-step-card primary-theme">
                       <div className="step-header">
                          <div className="step-number">01</div>
                          <div className="step-content">
                             <h3 className="flex items-center gap-2 text-primary font-bold"><Info size={20} /> Copy Strategic Prompt</h3>
                             <p className="text-xs text-muted">Copy this prompt and paste it into <a href="https://gemini.google.com" target="_blank" className="text-primary underline font-medium">Google Gemini</a> to generate viral segments.</p>
                          </div>
                       </div>
                       
                       <div className="relative group mt-4">
                          <textarea 
                             readOnly 
                             value={geminiPrompt} 
                             className="gemini-textarea readonly-code font-mono"
                          />
                          <button 
                             onClick={() => { navigator.clipboard.writeText(geminiPrompt); alert('Prompt copied to clipboard!') }}
                             className="copy-prompt-btn"
                          >
                             <Save size={16} /> Copy Strategic Prompt
                          </button>
                       </div>
                    </div>

                    {/* Step 2: Paste Response */}
                    <div className="gemini-step-card">
                       <div className="step-header">
                          <div className="step-number">02</div>
                          <div className="step-content">
                             <h3 className="flex items-center gap-2 font-bold"><Edit3 size={20} /> Paste Gemini Response</h3>
                             <p className="text-xs text-muted">Paste the JSON block returned by Gemini here to interpret the metadata.</p>
                          </div>
                       </div>

                       <div className="mt-4">
                          <textarea 
                             placeholder="Paste Gemini's JSON response here..."
                             value={geminiPasteText}
                             onChange={(e) => setGeminiPasteText(e.target.value)}
                             className="gemini-textarea editable-json font-mono"
                          />
                       </div>
                       
                       <div className="mt-6 flex flex-col gap-4">
                          <div className="file-upload-section">
                             <label className="text-[10px] text-muted font-bold uppercase tracking-widest opacity-60 mb-2 block">Alternative: Load From JSON File</label>
                             <div className="file-input-wrapper">
                                <input 
                                   type="file" 
                                   id="json-upload"
                                   accept=".json" 
                                   onChange={(e) => {
                                      const file = e.target.files[0];
                                      if (!file) return;
                                      const reader = new FileReader();
                                      reader.onload = (event) => setGeminiPasteText(event.target.result);
                                      reader.readAsText(file);
                                   }}
                                   className="hidden-file-input"
                                />
                                <label htmlFor="json-upload" className="custom-file-label">
                                   <Upload size={14} /> {geminiPasteText ? 'Change File' : 'Choose JSON File'}
                                </label>
                                {geminiPasteText && <span className="file-loaded-badge animate-fade-in">Data Loaded</span>}
                             </div>
                          </div>

                          <div className="flex gap-3 mt-2">
                             <button onClick={handleGeminiParse} className="generate-btn flex-1 m-0 shadow-lg hover:shadow-primary/25">
                                <CheckCircle size={20} /> Analyze & Extract
                             </button>
                             <button onClick={handleAnalyze} className="fallback-btn">
                                <RefreshCw size={16} /> Heatmap Fallback
                             </button>
                          </div>
                       </div>
                    </div>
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
                                            : <><svg width="13" height="13" viewBox="0 0 24 24" fill="currentColor"><path d="M23.5 6.2a3 3 0 0 0-2.1-2.1C19.5 3.5 12 3.5 12 3.5s-7.5 0-9.4.5A3 3 0 0 0 .5 6.2 31.3 31.3 0 0 0 0 12a31.3 31.3 0 0 0 .5 5.8 3 3 0 0 0 2.1 2.1c1.9.5 9.4.5 9.4.5s7.5 0 9.4-.5a3 3 0 0 0 2.1-2.1A31.3 31.3 0 0 0 24 12a31.3 31.3 0 0 0-.5-5.8zM9.7 15.5V8.5l6.3 3.5-6.3 3.5z" /></svg> Upload</>
                                        }
                                      </button>
                                    )}

                                    {/* Instagram Upload */}
                                    <button 
                                      onClick={() => handleInstagramUpload(vidUrl, title, caption)}
                                      disabled={instagramStatus[vidUrl] === 'uploading' || !selectedNiche}
                                      className={`btn-action ${
                                        instagramStatus[vidUrl] === 'success' 
                                          ? 'bg-green-900/40 border-green-700/50 text-green-400' 
                                          : 'bg-secondary hover:bg-secondary/80 text-white'
                                      } ${instagramStatus[vidUrl] === 'uploading' ? 'opacity-50 cursor-not-allowed' : ''}`}
                                    >
                                      {instagramStatus[vidUrl] === 'uploading' 
                                        ? <><Loader size={16} className="spinner" /> Posting...</> 
                                        : instagramStatus[vidUrl] === 'success'
                                          ? <><CheckCircle size={16} /> IG Ready (Re-upload)</>
                                          : instagramStatus[vidUrl] === 'failed' 
                                            ? <><RefreshCw size={16} /> Retry IG</> 
                                            : <><Smartphone size={16} /> Instagram</>
                                      }
                                    </button>
                                    <button 
                                      onClick={() => {
                                        const text = `${title}\n\n${caption}`;
                                        navigator.clipboard.writeText(text);
                                        alert('Details copied to clipboard!');
                                      }}
                                      className="btn-action bg-gray-800/40 border-gray-700/50 text-gray-300 hover:bg-gray-800/60"
                                      title="Copy Title & Caption"
                                    >
                                      <Copy size={16} />
                                    </button>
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
        ) : view === 'customization' ? (
          <div className="customization-view w-full mt-4 flex gap-16 min-h-[700px] items-start">
             {/* Sidebar: Theme List */}
             <div className="glass-panel w-40p shrink-0 flex flex-col items-start gap-4 p-6 self-stretch">
                <h2 className="panel-title mb-2 flex items-center gap-2"><Menu size={20} /> Themes</h2>
                <div className="flex flex-col w-full gap-2 overflow-y-auto max-h-[500px] custom-scrollbar">
                   {themes.map(t => (
                      <button 
                        key={t.id} 
                        className={`theme-list-item ${editingTheme?.id === t.id ? 'active' : ''}`}
                        onClick={() => startEditingTheme(t)}
                      >
                         <span className="flex-1 text-left truncate">✨ {t.name}</span>
                         {t.is_default === 1 && <span className="text-[10px] bg-primary/20 text-primary px-1.5 py-0.5 rounded-full font-bold">DEF</span>}
                      </button>
                   ))}
                </div>
                <button className="create-theme-btn w-full mt-auto" onClick={createNewTheme}>
                   <Plus size={16} /> Create Theme
                </button>
             </div>

             {/* Main: Editor & Preview */}
             {editingTheme ? (
                <div className="flex-1 w-60p flex gap-12 items-start">
                   {/* Editor Form */}
                   <div className="glass-panel flex-1 p-8">
                      <div className="flex justify-between items-center mb-10">
                         <div>
                            <h2 className="panel-title m-0 flex items-center gap-2"><Edit3 size={24} /> {editingTheme.id === 'new' ? 'New Theme' : 'Edit Theme'}</h2>
                            <p className="text-muted text-sm mt-1">Configure your signature viral style.</p>
                         </div>
                         {editingTheme.id !== 'new' && !editingTheme.is_default && (
                             <div className="flex items-center gap-3">
                                {!showDeleteConfirm ? (
                                   <button 
                                      className="delete-theme-link flex items-center gap-1 text-muted hover:text-error transition-colors" 
                                      onClick={(e) => { e.preventDefault(); e.stopPropagation(); setShowDeleteConfirm(true); }}
                                   >
                                      <Trash2 size={16} /> Delete Theme
                                   </button>
                                ) : (
                                   <div className="flex items-center gap-2 bg-error/10 p-1.5 rounded-lg border border-error/20 animate-in fade-in slide-in-from-right-2">
                                      <span className="text-[10px] font-bold text-error px-2">Confirm?</span>
                                      <button 
                                         className="bg-error text-white text-[10px] font-bold px-3 py-1 rounded-md hover:bg-error/80"
                                         onClick={(e) => { e.preventDefault(); e.stopPropagation(); handleDeleteTheme(editingTheme.id); }}
                                      >
                                         YES
                                      </button>
                                      <button 
                                         className="bg-white/10 text-white text-[10px] font-bold px-3 py-1 rounded-md hover:bg-white/20"
                                         onClick={(e) => { e.preventDefault(); e.stopPropagation(); setShowDeleteConfirm(false); }}
                                      >
                                         NO
                                      </button>
                                   </div>
                                )}
                             </div>
                          )}
                      </div>

                      <div className="space-y-10">
                         {/* Name Input */}
                         <div className="glass-input-group">
                            <label className="text-xs uppercase tracking-[0.2em] font-bold text-primary mb-2 block">Theme Identifier</label>
                            <input 
                               type="text" className="glass-input text-xl font-bold" 
                               value={editName} 
                               onChange={e => setEditName(e.target.value)} 
                               placeholder="Enter theme name..."
                            />
                         </div>

                         <div className="grid grid-cols-2 gap-10">
                            {/* Visuals Section */}
                            <div className="space-y-6">
                               <h3 className="text-sm font-bold flex items-center gap-2 border-b border-white/10 pb-2 mb-4">
                                  <Video size={16} className="text-primary" /> Visual Aesthetics
                               </h3>
                               
                               <div className="form-group mb-4">
                                  <label className="text-xs text-muted mb-2 block">Hook Style (Font & Alignment)</label>
                                  <div className="flex flex-col gap-2 bg-black/20 p-3 rounded-xl border border-white/5">
                                     <div className="flex gap-2">
                                        <select className="glass-input py-1 text-xs flex-1" value={editConfig.titleFont} onChange={e => setEditConfig({...editConfig, titleFont: e.target.value})}>
                                           <option value="Arial Black">Arial Black</option>
                                           <option value="Impact">Impact</option>
                                           <option value="Verdana">Verdana</option>
                                           <option value="Tahoma">Tahoma</option>
                                           <option value="Montserrat">Montserrat</option>
                                        </select>
                                        <input type="number" className="glass-input py-1 text-xs w-16" value={editConfig.titleFontSize} onChange={e => setEditConfig({...editConfig, titleFontSize: parseInt(e.target.value)})} />
                                     </div>
                                     <div className="flex gap-2">
                                        <select className="glass-input py-1 text-xs flex-1" value={editConfig.titleVertical} onChange={e => setEditConfig({...editConfig, titleVertical: e.target.value})}>
                                           <option value="top">Top</option>
                                           <option value="middle">Middle</option>
                                           <option value="bottom">Bottom</option>
                                        </select>
                                        <select className="glass-input py-1 text-xs flex-1" value={editConfig.titleHorizontal} onChange={e => setEditConfig({...editConfig, titleHorizontal: e.target.value})}>
                                           <option value="left">Left</option>
                                           <option value="center">Center</option>
                                           <option value="right">Right</option>
                                        </select>
                                     </div>
                                     <div className="flex items-center gap-4 mt-1">
                                        <div className="flex flex-col gap-1 items-center">
                                          <input type="color" value={editConfig.titleColor} onChange={e => setEditConfig({...editConfig, titleColor: e.target.value})} className="h-8 w-8 cursor-pointer rounded-lg bg-transparent border-none" />
                                          <span className="text-[10px] text-muted">Text</span>
                                        </div>
                                        <div className="flex flex-col gap-1 items-center">
                                          <input type="color" value={editConfig.titleBgColor} onChange={e => setEditConfig({...editConfig, titleBgColor: e.target.value})} className="h-8 w-8 cursor-pointer rounded-lg bg-transparent border-none" />
                                          <span className="text-[10px] text-muted">BG</span>
                                        </div>
                                     </div>
                                  </div>
                               </div>

                               <div className="form-group mb-4">
                                  <label className="text-xs text-muted mb-2 block">Subtitles Style (Font & Alignment)</label>
                                  <div className="flex flex-col gap-2 bg-black/20 p-3 rounded-xl border border-white/5">
                                     <div className="flex gap-2">
                                        <select className="glass-input py-1 text-xs flex-1" value={editConfig.subtitleFont} onChange={e => setEditConfig({...editConfig, subtitleFont: e.target.value})}>
                                           <option value="Arial Black">Arial Black</option>
                                           <option value="Impact">Impact</option>
                                           <option value="Verdana">Verdana</option>
                                           <option value="Tahoma">Tahoma</option>
                                           <option value="Montserrat">Montserrat</option>
                                        </select>
                                        <input type="number" className="glass-input py-1 text-xs w-16" value={editConfig.subtitleFontSize} onChange={e => setEditConfig({...editConfig, subtitleFontSize: parseInt(e.target.value)})} />
                                     </div>
                                     <div className="flex gap-2">
                                        <select className="glass-input py-1 text-xs flex-1" value={editConfig.subtitleVertical} onChange={e => setEditConfig({...editConfig, subtitleVertical: e.target.value})}>
                                           <option value="top">Top</option>
                                           <option value="middle">Middle</option>
                                           <option value="bottom">Bottom</option>
                                        </select>
                                        <select className="glass-input py-1 text-xs flex-1" value={editConfig.subtitleHorizontal} onChange={e => setEditConfig({...editConfig, subtitleHorizontal: e.target.value})}>
                                           <option value="left">Left</option>
                                           <option value="center">Center</option>
                                           <option value="right">Right</option>
                                        </select>
                                     </div>
                                     <div className="flex items-center gap-4 mt-1">
                                        <div className="flex flex-col gap-1 items-center">
                                          <input type="color" value={editConfig.subtitleColor} onChange={e => setEditConfig({...editConfig, subtitleColor: e.target.value})} className="h-8 w-8 cursor-pointer rounded-lg bg-transparent border-none" />
                                          <span className="text-[10px] text-muted">Text</span>
                                        </div>
                                        <div className="flex flex-col gap-1 items-center">
                                          <input type="color" value={editConfig.subtitleBgColor} onChange={e => setEditConfig({...editConfig, subtitleBgColor: e.target.value})} className="h-8 w-8 cursor-pointer rounded-lg bg-transparent border-none" />
                                          <span className="text-[10px] text-muted">BG</span>
                                        </div>
                                     </div>
                                  </div>
                               </div>

                               <div className="form-group">
                                  <label className="text-xs text-muted mb-2 block">Animation Style</label>
                                  <select className="glass-input py-2" value={editConfig.subtitleStyle} onChange={e => setEditConfig({...editConfig, subtitleStyle: e.target.value})}>
                                     <option value="popup">Dynamic Tracking Popup</option>
                                     <option value="karaoke">Classic Progressive Karaoke</option>
                                     <option value="word">Simulated Word-by-Word</option>
                                  </select>
                               </div>
                            </div>

                            {/* Processing Section */}
                            <div className="space-y-6">
                               <h3 className="text-sm font-bold flex items-center gap-2 border-b border-white/10 pb-2 mb-4">
                                  <Cpu size={16} className="text-primary" /> Processing Engine
                               </h3>
                               
                               <div className="form-group">
                                  <label className="text-xs text-muted mb-2 block">Crop Mechanic</label>
                                  <select className="glass-input py-2" value={editConfig.cropMode} onChange={e => setEditConfig({...editConfig, cropMode: e.target.value})}>
                                     <option value="auto_track">AI Auto-Track (Face Detect)</option>
                                     <option value="default">Traditional Center Crop</option>
                                     <option value="split_left">Asymmetric Split (Left)</option>
                                     <option value="split_right">Asymmetric Split (Right)</option>
                                  </select>
                               </div>

                               <div className="grid grid-cols-2 gap-4">
                                  <div className="form-group">
                                     <label className="text-xs text-muted mb-2 block">Hook Lang</label>
                                     <select className="glass-input py-2" value={editConfig.hookLanguage} onChange={e => setEditConfig({...editConfig, hookLanguage: e.target.value})}>
                                        <option value="en">English</option>
                                        <option value="id">Indonesian</option>
                                     </select>
                                  </div>
                                  <div className="form-group">
                                     <label className="text-xs text-muted mb-2 block">Subs Lang</label>
                                     <select className="glass-input py-2" value={editConfig.subtitleLanguage} onChange={e => setEditConfig({...editConfig, subtitleLanguage: e.target.value})}>
                                        <option value="mixed">Auto/Mixed</option>
                                        <option value="id">Indonesian</option>
                                        <option value="en">English</option>
                                     </select>
                                  </div>
                               </div>

                               <div className="form-group">
                                  <label className="text-xs text-muted mb-2 block">ElevenLabs Voice ID</label>
                                  <input 
                                     type="text" className="glass-input py-2 font-mono text-sm" 
                                     placeholder="Enter voice_id here..." 
                                     value={editConfig.voiceId} 
                                     onChange={e => setEditConfig({...editConfig, voiceId: e.target.value})} 
                                  />
                               </div>
                            </div>
                         </div>

                         <div className="pt-6 border-t border-white/10">
                            <button className="generate-btn w-full py-4 text-lg shadow-xl shadow-primary/30" onClick={() => handleSaveTheme(editName, editConfig, editingTheme.is_default)}>
                               <Save size={20} /> Deploy Theme Changes
                            </button>
                         </div>
                      </div>
                   </div>

                   {/* Live Preview Column */}
                   <div className="w-[340px] shrink-0 sticky top-8">
                      <div className="glass-panel p-6 bg-black/40 border-primary/30">
                        <h3 className="section-label text-center mb-6 text-primary tracking-widest uppercase text-xs">Live Canvas Mockup</h3>
                        
                        <div className="preview-mobile-frame mx-auto shadow-2xl shadow-primary/10">
                           {/* The vertical video simulated screen */}
                           <div className="mock-screen relative overflow-hidden bg-[#111]">
                              {/* Static background placeholder representing video content */}
                              <div className="absolute inset-0 bg-gradient-to-br from-[#222] to-[#000] opacity-80" />
                              <div className="absolute top-1/4 left-1/2 -translate-x-1/2 w-48 h-48 bg-primary/5 rounded-full blur-[80px]" />
                              
                              {/* Mock Status Bar */}
                              <div className="absolute top-0 w-full p-2 flex justify-between px-4 opacity-50 z-20">
                                 <span className="text-[10px] font-bold text-white">9:41</span>
                                 <div className="flex gap-1">
                                    <div className="w-3 h-2 bg-white rounded-sm" />
                                    <div className="w-3 h-2 bg-white rounded-sm" />
                                 </div>
                              </div>

                              {/* Hook Title Preview */}
                              <div 
                                 className="mock-hook-overlay"
                                 style={{ 
                                    backgroundColor: editConfig.titleBgColor, 
                                    color: editConfig.titleColor,
                                    fontSize: '18px',
                                    padding: '8px 12px',
                                    borderRadius: '4px',
                                    fontWeight: '900',
                                    textAlign: editConfig.titleHorizontal || 'center',
                                    position: 'absolute',
                                    width: '80%',
                                    left: editConfig.titleHorizontal === 'left' ? '5%' : editConfig.titleHorizontal === 'right' ? '15%' : '10%',
                                    zIndex: 10,
                                    transform: 'rotate(-2deg)',
                                    boxShadow: `0 10px 30px -10px ${editConfig.titleBgColor}80`,
                                    top: editConfig.titleVertical === 'top' ? '15%' : editConfig.titleVertical === 'middle' ? '40%' : '65%',
                                    fontFamily: editConfig.titleFont || 'Arial Black'
                                 }}
                              >
                                 VIRAL HOOK SAMPLE
                              </div>

                              {/* Subtitle Preview */}
                              <div 
                                 className="mock-subtitle-overlay"
                                 style={{ 
                                    backgroundColor: editConfig.subtitleBgColor, 
                                    color: editConfig.subtitleColor,
                                    fontSize: '14px',
                                    padding: '6px 12px',
                                    fontWeight: '700',
                                    textAlign: editConfig.subtitleHorizontal || 'center',
                                    position: 'absolute',
                                    width: '70%',
                                    left: editConfig.subtitleHorizontal === 'left' ? '5%' : editConfig.subtitleHorizontal === 'right' ? '25%' : '15%',
                                    zIndex: 10,
                                    bottom: editConfig.subtitleVertical === 'bottom' ? '15%' : editConfig.subtitleVertical === 'middle' ? '45%' : '75%',
                                    fontFamily: editConfig.subtitleFont || 'Arial Black'
                                 }}
                              >
                                 {editConfig.subtitleStyle === 'karaoke' ? (
                                    <div className="flex gap-1 justify-center">
                                       <span style={{ opacity: 0.5 }}>This</span>
                                       <span style={{ textDecoration: 'underline solid 2px', textUnderlineOffset: '4px' }}>Style</span>
                                       <span style={{ opacity: 0.5 }}>Progressive</span>
                                    </div>
                                 ) : editConfig.subtitleStyle === 'word' ? (
                                    'TRACKING...'
                                 ) : (
                                    <div style={{ transform: 'scale(1.1)', transition: 'all 0.1s ease' }}>POP! EFFECT</div>
                                 )}
                              </div>
                              
                              {/* Bottom UI Mocks */}
                              <div className="absolute bottom-4 left-4 flex flex-col gap-3 opacity-80">
                                 <div className="w-24 h-3 bg-white/20 rounded-full" />
                                 <div className="w-16 h-3 bg-white/10 rounded-full" />
                              </div>
                              <div className="absolute bottom-4 right-4 flex flex-col gap-4 opacity-80">
                                 <div className="w-8 h-8 rounded-full bg-white/10 border border-white/20" />
                                 <div className="w-8 h-8 rounded-full bg-white/10 border border-white/20" />
                                 <div className="w-8 h-8 rounded-full bg-white/10 border border-white/20" />
                              </div>
                           </div>
                        </div>
                        
                        <div className="mt-8 bg-error/10 border border-error/20 p-4 rounded-xl flex items-start gap-3">
                           <Info size={16} className="text-error mt-0.5 shrink-0" />
                           <p className="text-[11px] text-error/80 leading-relaxed">
                              Previews are simulated mockups. Final video rendering uses <strong>libass</strong> with BGR color space for ultra-sharp subtitles.
                           </p>
                        </div>
                      </div>
                   </div>
                </div>
             ) : (
                <div className="flex-1 w-60p glass-panel flex flex-col items-center justify-center p-20 text-muted border-dashed border-2 bg-white/[0.02]">
                   <div className="w-24 h-24 rounded-3xl bg-primary/5 flex items-center justify-center mb-8 border border-primary/10">
                      <Settings size={48} className="opacity-20 text-primary" />
                   </div>
                   <h3 className="text-xl font-bold mb-2">Theme Management Studio</h3>
                   <p className="max-w-md text-center opacity-60">Select an existing theme from the sidebar or create a new aesthetic to redefine your video output.</p>
                </div>
             )}
          </div>
        ) : view === 'history' ? (
          <div className="history-view glass-panel w-full mt-4">
            <div className="flex justify-between items-center mb-6">
              <div>
                <h2 className="panel-title mb-0"><History size={20} /> Clip History</h2>
                <p className="text-muted text-sm">Managed data and stale content (older than 7 days)</p>
              </div>
              <div className="flex items-center gap-3">
                <button 
                  className={`tbl-btn ${showHistoryFilters ? 'tbl-btn-retry' : ''}`}
                  onClick={() => setShowHistoryFilters(!showHistoryFilters)}
                  title="Toggle Controls"
                >
                  <Filter size={16} /> {showHistoryFilters ? 'Hide Controls' : 'Show Controls'}
                </button>
                <button className="cleanup-btn" onClick={handleCleanup}>
                  <Clock size={16} /> Cleanup Stale Data
                </button>
              </div>
            </div>

            {showHistoryFilters && (
              <div className="history-filters-bar animate-fade-in flex flex-row flex-wrap justify-between items-center gap-10 mb-8 p-10 glass-panel bg-white/5 border-white/10 rounded-2xl">
              <div className="flex items-center gap-4">
                <div className="flex items-center gap-2 mr-4">
                  <Filter size={18} className="text-primary" />
                  <span className="text-xs font-bold uppercase tracking-widest opacity-60">Control:</span>
                </div>
                
                <select 
                  className="filter-select"
                  value={filterNiche}
                  onChange={e => setFilterNiche(e.target.value)}
                >
                  <option value="all">All Niches</option>
                  {[...new Set(history.map(h => h.management_id).filter(Boolean))].map(n => (
                    <option key={n} value={n}>{n.toUpperCase()}</option>
                  ))}
                </select>

                <select 
                  className="filter-select"
                  value={filterStatus}
                  onChange={e => setFilterStatus(e.target.value)}
                >
                  <option value="all">All Upload Status</option>
                  <option value="yt-uploaded">YouTube: Uploaded</option>
                  <option value="yt-pending">YouTube: Pending</option>
                  <option value="ig-uploaded">Instagram: Uploaded</option>
                  <option value="ig-pending">Instagram: Pending</option>
                </select>

                <select 
                  className="filter-select"
                  value={sortBy}
                  onChange={e => setSortBy(e.target.value)}
                >
                  <option value="newest">Newest First</option>
                  <option value="oldest">Oldest First</option>
                </select>
              </div>

              <div className="flex items-center gap-3">
                {showHistorySearch && (
                  <div className="relative animate-fade-in" style={{ minWidth: '300px' }}>
                    <Search size={16} className="absolute left-4 top-1/2 -translate-y-1/2 text-muted" />
                    <input 
                      type="text" 
                      placeholder="Search titles or captions..."
                      className="filter-input pl-11 w-full"
                      value={filterSearch}
                      onChange={e => setFilterSearch(e.target.value)}
                      autoFocus
                    />
                  </div>
                )}
                <button 
                  className={`search-toggle-btn ${showHistorySearch ? 'active' : ''}`}
                  onClick={() => setShowHistorySearch(!showHistorySearch)}
                  title="Toggle Search"
                >
                  {showHistorySearch ? <X size={20} /> : <Search size={20} />}
                </button>
              </div>
            </div>
            )}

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
                    {filteredHistory.map((item) => {
                      const vidUrl = `/clips/${item.clip_filename}`
                      const status = uploadStatus[vidUrl]
                      const isUploading = status === 'uploading'
                      const isLive = item.upload_link || (status?.startsWith('http') ? status : null)
                      const isFailed = status === 'failed'
                      
                      const localTime = formatLocalTime(item.created_at)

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
                              <span className="text-sm font-medium">{localTime.date}</span>
                              <span className="text-xs text-muted">{localTime.time}</span>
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
                                        : <><svg width="13" height="13" viewBox="0 0 24 24" fill="currentColor"><path d="M23.5 6.2a3 3 0 0 0-2.1-2.1C19.5 3.5 12 3.5 12 3.5s-7.5 0-9.4.5A3 3 0 0 0 .5 6.2 31.3 31.3 0 0 0 0 12a31.3 31.3 0 0 0 .5 5.8 3 3 0 0 0 2.1 2.1c1.9.5 9.4.5 9.4.5s7.5 0 9.4-.5a3 3 0 0 0 2.1-2.1A31.3 31.3 0 0 0 24 12a31.3 31.3 0 0 0-.5-5.8zM9.7 15.5V8.5l6.3 3.5-6.3 3.5z" /></svg> Upload</>
                                    }
                                  </button>
                                </>
                              )}

                              {/* Instagram Upload (History) */}
                              <button
                                onClick={() => handleInstagramUpload(vidUrl, item.title, item.caption)}
                                disabled={instagramStatus[vidUrl] === 'uploading' || !selectedNiche}
                                className={`tbl-btn ${
                                  (instagramStatus[vidUrl] === 'success' || item.upload_link_ig) 
                                    ? 'bg-green-900/40 border-green-700/50 text-green-400' 
                                    : instagramStatus[vidUrl] === 'failed' 
                                      ? 'bg-red-900/40 border-red-700/50 text-red-200' 
                                      : 'tbl-btn-ig'
                                } w-full mt-1`}
                              >
                                {instagramStatus[vidUrl] === 'uploading'
                                  ? <><Loader size={13} className="spinner" /> Posting...</>
                                  : (instagramStatus[vidUrl] === 'success' || item.upload_link_ig)
                                    ? <><CheckCircle size={13} /> IG Ready (Retry)</>
                                    : instagramStatus[vidUrl] === 'failed'
                                      ? <>↺ Retry IG</>
                                      : <><Smartphone size={13} /> Instagram</>
                                }
                              </button>

                              <div className="flex gap-2 w-full mt-1">
                                <button
                                  onClick={() => handleDownload(vidUrl, item.title)}
                                  className="tbl-btn tbl-btn-download flex-1"
                                >
                                  <Download size={13} />
                                </button>
                                <button
                                  onClick={() => {
                                    const text = `${item.title}\n\n${item.caption}`;
                                    navigator.clipboard.writeText(text);
                                    alert('Details copied to clipboard!');
                                  }}
                                  className="tbl-btn tbl-btn-upload flex-1"
                                  title="Copy Title & Caption"
                                >
                                  <Copy size={13} />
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
          <div className="accounts-view w-full mt-4">
            <div className="flex justify-between items-end mb-8">
              <div>
                <h2 className="text-3xl font-bold mb-2 flex items-center gap-3">
                  <Settings size={32} className="text-primary" />
                  Management Center
                </h2>
                <p className="text-muted text-lg">Orchestrate your multi-platform content ecosystem.</p>
              </div>
            </div>

            <div className="account-stats-banner mb-16">
              <div className="stat-card">
                <span className="stat-label">Active Niches</span>
                <span className="stat-value">{accountSets.length}</span>
              </div>
              <div className="stat-card">
                <span className="stat-label">Platforms Linked</span>
                <span className="stat-value">{accountSets.reduce((acc, curr) => acc + (curr.yt_token_path ? 1 : 0) + 1, 0)}</span>
              </div>
              <div className="stat-card">
                <span className="stat-label">System Health</span>
                <span className="stat-value text-success">Optimal</span>
              </div>
            </div>

            <div className="accounts-grid">
              {accountLoading ? (
                <div className="col-span-full flex justify-center p-20"><Loader className="spinner" size={48} /></div>
              ) : accountSets.length === 0 ? (
                <div
                  className="col-span-full add-account-card h-64"
                  onClick={() => setShowAddNiche(true)}
                >
                  <div className="w-16 h-16 rounded-full bg-primary/10 flex items-center justify-center mb-4">
                    <Plus size={32} className="text-primary" />
                  </div>
                  <h3 className="text-xl font-bold">No niches found</h3>
                  <p className="text-muted">Click here to establish your first content niche.</p>
                </div>
              ) : (
                accountSets.map(acc => (
                  <div key={acc.management_id} className="account-card group">
                    <div className="account-card-header">
                      <div>
                        {editingNicheId === acc.management_id ? (
                          <div className="flex items-center gap-2 mb-3">
                            <input 
                              type="text"
                              className="glass-input py-1 px-2 text-xs w-32"
                              value={nicheRenameValue}
                              autoFocus
                              onChange={(e) => setNicheRenameValue(e.target.value.toLowerCase().replace(/\s+/g, '-'))}
                              onBlur={() => handleRenameNiche(acc.management_id)}
                              onKeyDown={(e) => e.key === 'Enter' && handleRenameNiche(acc.management_id)}
                            />
                            <button onClick={() => handleRenameNiche(acc.management_id)} className="text-success"><CheckCircle size={14}/></button>
                          </div>
                        ) : (
                          <div className="flex items-center gap-2 mb-3">
                            <div className="niche-badge">{acc.management_id}</div>
                            <button 
                              onClick={() => { setEditingNicheId(acc.management_id); setNicheRenameValue(acc.management_id); }}
                              className="p-1 text-muted hover:text-primary transition-colors rounded-md hover:bg-white/5"
                              title="Rename Niche"
                            >
                              <Edit3 size={14} />
                            </button>
                          </div>
                        )}
                        <h3 className="text-xl font-bold tracking-tight">
                          {acc.management_id.charAt(0).toUpperCase() + acc.management_id.slice(1)} Channel
                        </h3>
                      </div>
                      <button
                        onClick={() => handleDeleteAccount(acc.management_id)}
                        className="p-2 text-muted hover:text-error transition-colors rounded-lg hover:bg-error/10"
                      >
                        <Trash2 size={18} />
                      </button>
                    </div>

                    <div className="platform-status-list">
                      {/* YouTube Platform */}
                      <div className="platform-item">
                        <div className="platform-icon-box" style={{ color: '#FF0000' }}>
                          <svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor"><path d="M23.5 6.2a3 3 0 0 0-2.1-2.1C19.5 3.5 12 3.5 12 3.5s-7.5 0-9.4.5A3 3 0 0 0 .5 6.2 31.3 31.3 0 0 0 0 12a31.3 31.3 0 0 0 .5 5.8 3 3 0 0 0 2.1 2.1c1.9.5 9.4.5 9.4.5s7.5 0 9.4-.5a3 3 0 0 0 2.1-2.1A31.3 31.3 0 0 0 24 12a31.3 31.3 0 0 0-.5-5.8zM9.7 15.5V8.5l6.3 3.5-6.3 3.5z" /></svg>
                        </div>
                        <div className="platform-info">
                          <span className="platform-name">YouTube Shorts</span>
                          <span className="platform-status-text">{acc.yt_token_path ? 'Authorized' : 'Pending Setup'}</span>
                        </div>
                        <div className={`status-dot ${acc.yt_token_path ? 'active' : 'pending'}`} />
                      </div>

                      {/* Instagram Platform */}
                      <div className="platform-item">
                        <div className="platform-icon-box" style={{ background: 'linear-gradient(45deg, #f09433, #bc1888)' }}>
                          <Smartphone size={20} color="white" />
                        </div>
                        <div className="platform-info">
                          <span className="platform-name">Instagram Reels</span>
                          <span className="platform-status-text">Active Session</span>
                        </div>
                        <div className="status-dot active" />
                      </div>
                    </div>

                    <div className="account-card-actions">
                      {!acc.yt_token_path && (
                        <button
                          onClick={() => handleConnectYoutube(acc.management_id)}
                          className="tbl-btn tbl-btn-upload"
                        >
                          Auth YouTube
                        </button>
                      )}
                      <button
                        onClick={() => handleIgChallengeInit(acc.management_id)}
                        className="tbl-btn bg-white/5 border border-white/10 hover:bg-white/10"
                      >
                        Re-verify IG
                      </button>
                      <button
                        onClick={() => handleIgReset(acc.management_id)}
                        className="p-2 bg-white/5 border border-white/10 rounded-lg hover:bg-white/10 text-muted hover:text-white"
                        title="Reset Session"
                      >
                        <RefreshCw size={16} />
                      </button>
                    </div>

                    {/* Hover Glow Effect */}
                    <div className="absolute inset-0 opacity-0 group-hover:opacity-100 pointer-events-none transition-opacity duration-500"
                      style={{ background: 'radial-gradient(circle at top right, var(--primary-glow), transparent 60%)' }} />
                  </div>
                ))
              )}

              {accountSets.length > 0 && (
                <div
                  className="account-card add-account-card"
                  onClick={() => setShowAddNiche(true)}
                >
                  <Plus size={32} className="text-muted group-hover:text-primary transition-colors" />
                  <span className="font-semibold text-muted">Add Another Niche</span>
                </div>
              )}
            </div>

            {/* Add Niche Modal */}
            {showAddNiche && (
              <div className="fixed inset-0 bg-black/80 backdrop-blur-md z-[100] flex items-center justify-center p-4">
                <div className="glass-panel max-w-2xl w-full p-12 border-primary/20 relative shadow-2xl animate-fade-in overflow-hidden">
                  <button
                    onClick={() => setShowAddNiche(false)}
                    className="modal-close-btn"
                    title="Close"
                  >
                    <X size={20} />
                  </button>

                  <div className="mb-8">
                    <h2 className="text-2xl font-bold mb-2 flex items-center gap-3">
                      <div className="w-10 h-10 rounded-xl bg-primary/20 flex items-center justify-center">
                        <Plus className="text-primary" size={24} />
                      </div>
                      Instantiate New Niche
                    </h2>
                    <p className="text-muted">Define the parameters for your new content vertical.</p>
                  </div>

                  <form onSubmit={handleAddAccount} className="space-y-6">
                    <div className="glass-input-group">
                      <label className="text-xs uppercase tracking-widest font-bold text-primary/80">Vertical Identifier</label>
                      <input
                        type="text" required
                        className="glass-input text-lg"
                        placeholder="e.g. motiv-finance, gaming-daily"
                        value={newNiche.id}
                        onChange={e => setNewNiche({ ...newNiche, id: e.target.value.toLowerCase().replace(/\s+/g, '-') })}
                      />
                    </div>

                    <div className="grid grid-cols-2 gap-6">
                      <div className="glass-input-group">
                        <label className="text-xs uppercase tracking-widest font-bold text-muted">IG Account Handle</label>
                        <input
                          type="text" required className="glass-input"
                          placeholder="@username"
                          value={newNiche.user}
                          onChange={e => setNewNiche({ ...newNiche, user: e.target.value })}
                        />
                      </div>
                      <div className="glass-input-group">
                        <label className="text-xs uppercase tracking-widest font-bold text-muted">IG Security Key</label>
                        <input
                          type="password" required className="glass-input"
                          placeholder="••••••••"
                          value={newNiche.pass}
                          onChange={e => setNewNiche({ ...newNiche, pass: e.target.value })}
                        />
                      </div>
                    </div>

                    <div className="glass-input-group">
                      <label className="text-xs uppercase tracking-widest font-bold text-muted">YouTube API Credentials (JSON)</label>
                      <div className="file-input-wrapper">
                        <input
                          id="file-upload"
                          type="file" accept=".json" required className="hidden"
                          onChange={e => setNewNiche({ ...newNiche, file: e.target.files[0] })}
                        />
                        <label htmlFor="file-upload" className="file-input-label">
                          <FileText size={20} className="text-primary" />
                          <span className="flex-1">{newNiche.file ? newNiche.file.name : 'Select client_secret.json...'}</span>
                        </label>
                      </div>
                    </div>

                    <div className="flex gap-4 mt-10">
                      <button
                        type="button"
                        onClick={() => setShowAddNiche(false)}
                        className="flex-1 px-6 py-4 bg-white/5 border border-white/10 rounded-xl font-bold hover:bg-white/10 transition-all"
                      >
                        Cancel
                      </button>
                      <button type="submit" className="flex-[2] generate-btn py-4 rounded-xl shadow-lg shadow-primary/20">
                        Initialize Ecosystem
                      </button>
                    </div>
                  </form>
                </div>
              </div>
            )}
          </div>
        )}
      </main>

      {/* Instagram Challenge Modal */}
      {igChallengeNiche && (
        <div className="fixed inset-0 bg-black/80 backdrop-blur-md z-[100] flex items-center justify-center p-4">
          <div className="glass-panel max-w-md w-full p-10 border-primary/20 relative shadow-2xl">
            <button
              onClick={() => setIgChallengeNiche(null)}
              className="absolute top-6 right-6 p-2 text-muted hover:text-white hover:bg-white/10 rounded-full transition-all"
            >
              <X size={24} />
            </button>

            <div className="mb-8 text-center">
              <div className="w-16 h-16 rounded-2xl bg-orange-500/10 flex items-center justify-center mx-auto mb-4">
                <CheckCircle className="text-orange-500" size={32} />
              </div>
              <h2 className="text-2xl font-bold mb-1">Verify Identity</h2>
              <p className="text-muted">Security checkpoint for <strong>{igChallengeNiche.toUpperCase()}</strong></p>
            </div>

            <div className="glass-input-group mb-8">
              <label className="text-xs uppercase tracking-widest font-bold text-muted mb-3 block text-center">Select Verification Channel</label>
              <div className="flex gap-4">
                <label
                  className={`flex-1 p-4 rounded-xl border flex flex-col items-center gap-2 cursor-pointer transition-all ${igChoice === '0' ? 'bg-primary/10 border-primary shadow-[0_0_20px_rgba(var(--primary-rgb),0.2)]' : 'bg-white/5 border-white/10 hover:bg-white/10'}`}
                >
                  <input
                    type="radio" name="igChoice" value="0"
                    checked={igChoice === '0'} onChange={() => setIgChoice('0')}
                    className="hidden"
                  />
                  <span className="text-xl">📧</span>
                  <span className="font-semibold">Email</span>
                </label>
                <label
                  className={`flex-1 p-4 rounded-xl border flex flex-col items-center gap-2 cursor-pointer transition-all ${igChoice === '1' ? 'bg-primary/10 border-primary shadow-[0_0_20px_rgba(var(--primary-rgb),0.2)]' : 'bg-white/5 border-white/10 hover:bg-white/10'}`}
                >
                  <input
                    type="radio" name="igChoice" value="1"
                    checked={igChoice === '1'} onChange={() => setIgChoice('1')}
                    className="hidden"
                  />
                  <span className="text-xl">📱</span>
                  <span className="font-semibold">SMS</span>
                </label>
              </div>
            </div>

            <button
              onClick={() => handleIgChallengeInit(igChallengeNiche, igChoice)}
              className="w-full mb-8 py-3 bg-white/5 border border-white/10 rounded-xl font-semibold hover:bg-white/10 text-primary transition-all"
            >
              Request New Code
            </button>

            <div className="glass-input-group">
              <label className="text-xs uppercase tracking-widest font-bold text-muted mb-3 block text-center">Enter 6-Digit Code</label>
              <input
                type="text" maxLength={6} placeholder="000000"
                className="glass-input text-center text-3xl tracking-[0.5em] font-mono py-4"
                style={{ letterSpacing: '0.5em', textIndent: '0.25em' }}
                value={igCode} onChange={e => setIgCode(e.target.value)}
              />
            </div>

            <div className="mt-10">
              <button
                onClick={handleIgChallengeResolve}
                disabled={igResolving || igCode.length < 6}
                className="generate-btn w-full py-4 rounded-xl shadow-xl shadow-primary/20"
              >
                {igResolving ? <Loader className="spinner" size={20} /> : 'Submit Verification'}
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
