import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.jsx'
import HandOver from './pages/Homepage.jsx'

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <HandOver/>
  </StrictMode>,
)
