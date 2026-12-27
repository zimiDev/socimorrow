import { ref } from 'vue'
import lab from '../api/lab'

// Where users of this server get its source (AGPL section 13); the server may override it
export const sourceUrl = ref('https://github.com/zimiDev/socimorrow')

let loading = null
export const loadSourceUrl = () => {
  loading ??= lab.meta().then((meta) => { if (meta.source_url) sourceUrl.value = meta.source_url }).catch(() => { loading = null })
}
