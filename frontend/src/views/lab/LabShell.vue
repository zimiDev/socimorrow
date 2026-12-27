<template>
  <div class="lab">
    <a class="skip" href="#lab-main">{{ $t('lab.nav.skip') }}</a>
    <header class="lab-header">
      <router-link to="/" class="brand" :aria-label="$t('main.brandHome')"><img src="../../assets/logo/socimorrow-logo-dark.svg" alt="SociMorrow" class="brand-logo" /></router-link>
      <nav :aria-label="$t('lab.nav.main')">
        <router-link to="/">{{ $t('lab.nav.experiments') }}</router-link>
        <router-link to="/settings">{{ $t('lab.nav.settings') }}</router-link>
      </nav>
    </header>
    <main id="lab-main" class="lab-main">
      <router-view :key="$route.params.id || $route.name" />
    </main>
    <footer class="lab-footer"><SourceLink /></footer>
  </div>
</template>

<script setup>
import '../../styles/lab.css'
import SourceLink from '../../components/SourceLink.vue'
</script>
