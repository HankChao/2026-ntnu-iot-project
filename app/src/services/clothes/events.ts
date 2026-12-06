// Change notices for open pages (other tabs included); sent only after the write succeeded.
// They go through the event bus to /ws (ws/broadcaster.ts) and carry no data: pages reload what they show.
import { globalEventBus, type DryingChangedEvent } from '../../lib/event-bus';

export function announceDryingChange(entity: DryingChangedEvent['entity'], action: DryingChangedEvent['action'], id: string | null = null) {
  globalEventBus.emit('drying_changed', { entity, action, id, timestamp: new Date().toISOString() });
}
