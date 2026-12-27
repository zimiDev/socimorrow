import { createRouter, createWebHistory } from 'vue-router'
import LabShell from '../views/lab/LabShell.vue'
import LabDashboard from '../views/lab/LabDashboard.vue'

// Everything but the lab dashboard is code-split
const ExperimentLayout = () => import('../views/lab/ExperimentLayout.vue')
const SettingsView = () => import('../views/lab/SettingsView.vue')
const labPages = {
  builder: ['', () => import('../views/lab/BuilderView.vue')],
  population: ['population', () => import('../views/lab/PopulationView.vue')],
  scenarios: ['scenarios', () => import('../views/lab/ScenariosView.vue')],
  run: ['run', () => import('../views/lab/MonitorView.vue')],
  tournament: ['tournament', () => import('../views/lab/TournamentView.vue')],
  compare: ['compare', () => import('../views/lab/CompareView.vue')],
  dynamics: ['dynamics', () => import('../views/lab/DynamicsView.vue')],
  risk: ['risk', () => import('../views/lab/RiskView.vue')],
  report: ['report', () => import('../views/lab/ReportView.vue')]
}

// Legacy document pipeline (needs Zep and LLM keys)
const Home = () => import('../views/Home.vue')
const Process = () => import('../views/MainView.vue')
const SimulationView = () => import('../views/SimulationView.vue')
const SimulationRunView = () => import('../views/SimulationRunView.vue')
const ReportView = () => import('../views/ReportView.vue')
const InteractionView = () => import('../views/InteractionView.vue')
const NotFound = () => import('../views/NotFound.vue')

const routes = [
  {
    path: '/',
    component: LabShell,
    children: [
      { path: '', name: 'lab-dashboard', component: LabDashboard },
      { path: 'settings', name: 'lab-settings', component: SettingsView },
      {
        path: 'experiments/:id',
        component: ExperimentLayout,
        children: Object.entries(labPages).map(([name, [path, component]]) => ({ path, name: `lab-${name}`, component }))
      }
    ]
  },
  { path: '/legacy', name: 'Home', component: Home },
  {
    path: '/legacy/process/:projectId',
    name: 'Process',
    component: Process,
    props: true
  },
  {
    path: '/legacy/simulation/:simulationId',
    name: 'Simulation',
    component: SimulationView,
    props: true
  },
  {
    path: '/legacy/simulation/:simulationId/start',
    name: 'SimulationRun',
    component: SimulationRunView,
    props: true
  },
  {
    path: '/legacy/report/:reportId',
    name: 'Report',
    component: ReportView,
    props: true
  },
  {
    path: '/legacy/interaction/:reportId',
    name: 'Interaction',
    component: InteractionView,
    props: true
  },
  // Bookmarks from before the legacy pipeline moved under /legacy
  ...['/process/:id', '/simulation/:id', '/simulation/:id/start', '/report/:id', '/interaction/:id'].map((path) => ({
    path,
    redirect: (to) => ({ path: `/legacy${to.path}`, query: to.query, hash: to.hash })
  })),
  {
    path: '/:pathMatch(.*)*',
    name: 'NotFound',
    component: NotFound
  }
]

const router = createRouter({
  history: createWebHistory(),
  routes
})

export default router
