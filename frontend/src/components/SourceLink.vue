<template>
  <a class="source-link" :href="url" target="_blank" rel="noopener noreferrer" title="AGPL-3.0: the source code of this program">{{ $t('common.sourceCode') }}</a>
</template>

<script setup>
import { onMounted } from 'vue'
import { sourceUrl as url, loadSourceUrl } from '../utils/sourceUrl'

onMounted(loadSourceUrl)
</script>

<style scoped>
.source-link { color: inherit; font-size: 12px; white-space: nowrap; text-decoration: underline; }
</style>
