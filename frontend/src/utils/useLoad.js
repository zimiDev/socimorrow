import { ref, shallowRef } from 'vue'

// Loading/error/data state of one request. A newer call wins over a slower old one.
export const useLoad = (fn, { immediate = true } = {}) => {
  const data = shallowRef(null)
  const error = ref('')
  const status = ref(null)
  const loading = ref(false)
  let latest = 0
  const reload = async () => {
    const mine = ++latest
    loading.value = true
    error.value = ''
    status.value = null
    try {
      const value = await fn()
      if (mine === latest) data.value = value
    } catch (e) {
      if (mine !== latest) return
      data.value = null
      status.value = e.response?.status ?? null
      error.value = e.message
    } finally {
      if (mine === latest) loading.value = false
    }
  }
  if (immediate) reload()
  return { data, error, status, loading, reload }
}

// A user action: one at a time, errors kept for display
export const useAction = () => {
  const busy = ref(false)
  const error = ref('')
  const run = async (fn) => {
    if (busy.value) return false
    busy.value = true
    error.value = ''
    try {
      await fn()
      return true
    } catch (e) {
      error.value = e.message
      return false
    } finally {
      busy.value = false
    }
  }
  return { busy, error, run }
}
