import { onBeforeUnmount, ref, watch } from 'vue'

// Content width of an element, for SVG charts that redraw on resize
export const useWidth = (element, initial = 600) => {
  const width = ref(initial)
  const observer = new ResizeObserver(([entry]) => {
    if (entry.contentRect.width > 0) width.value = Math.floor(entry.contentRect.width)
  })
  watch(element, (node, old) => {
    if (old) observer.unobserve(old)
    if (node) observer.observe(node)
  })
  onBeforeUnmount(() => observer.disconnect())
  return width
}
