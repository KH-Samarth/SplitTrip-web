import { useCallback, useEffect, useState } from 'react'

function currentLocation() {
  return {
    pathname: window.location.pathname === '/' ? '/dashboard' : window.location.pathname,
    state: window.history.state,
  }
}

export function useBrowserRouter() {
  const [location, setLocation] = useState(currentLocation)

  useEffect(() => {
    if (window.location.pathname === '/') {
      window.history.replaceState(window.history.state, '', '/dashboard')
    }

    function syncLocation() {
      setLocation(currentLocation())
    }

    window.addEventListener('popstate', syncLocation)
    return () => window.removeEventListener('popstate', syncLocation)
  }, [])

  const navigate = useCallback((pathname, options = {}) => {
    const { state = null, replace = false } = options
    if (replace) window.history.replaceState(state, '', pathname)
    else window.history.pushState(state, '', pathname)
    setLocation({ pathname, state })
  }, [])

  return { location, navigate }
}
