// Chart.js defaults that follow the light / dark theme. Imported by every component that draws with
// Chart.js (so Chart.js loads with those pages, not with the first screen).
import { Chart } from 'chart.js';
import { watch } from 'vue';
import { PALETTE, themeMode, type Palette } from '../composables/useTheme';

function applyChartDefaults(p: Palette) {
  Chart.defaults.color = p.mu;
  Chart.defaults.borderColor = p.grid;
  Chart.defaults.font.family = "'Noto Sans TC', 'Space Grotesk', sans-serif";
  // The tooltip defaults only exist once the plugin is registered; set() creates the path either way.
  Chart.defaults.set('plugins.tooltip', { backgroundColor: p.tooltip });
  // Charts that don't build their options from the palette (air box pages) pick up the new defaults here.
  Object.values(Chart.instances).forEach((chart) => chart.update('none'));
}

watch(themeMode, (mode) => applyChartDefaults(PALETTE[mode]), { immediate: true });
