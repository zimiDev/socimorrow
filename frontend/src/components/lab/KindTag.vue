<template>
  <span v-if="kind" class="kind" :class="`kind-${kind}`" :title="$t(`lab.kindHelp.${kind}`)">{{ $t(`lab.kind.${kind}`) }}</span>
</template>

<script setup>
defineProps({ kind: String })
</script>
