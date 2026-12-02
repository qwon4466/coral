import React from 'react'
import { createRoot } from 'react-dom/client'
import App from './App.jsx'
import './styles.css'
import './coral-theme.css'
import './coral-features.css'

createRoot(document.getElementById('root')).render(<React.StrictMode><App /></React.StrictMode>)
