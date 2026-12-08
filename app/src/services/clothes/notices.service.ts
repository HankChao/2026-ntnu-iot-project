// Drying notices for the overview (docs/DRY-DETECTION.md「通知」). The dryness detection creates them
// (dryWatch.ts); pages list them and mark them read. Every change is announced as
// drying_changed { entity: 'notice' } so open pages reload instead of polling.
import { HttpError } from '../../lib/errors';
import { isUuid } from '../../lib/validation';
import { listNotices, markAllNoticesRead, markNoticeRead } from '../../db/repositories/notices.repo';
import { announceDryingChange } from './events';

export const NOTICE_LIMIT = 50;

export const getNotices = (unreadOnly: boolean) => listNotices(unreadOnly, NOTICE_LIMIT);

export async function readNotice(id: string) {
  if (!isUuid(id) || !await markNoticeRead(id)) throw new HttpError(404, '找不到這則通知');
  announceDryingChange('notice', 'update', id);
}

export async function readAllNotices() {
  const count = await markAllNoticesRead();
  if (count) announceDryingChange('notice', 'update', null);
  return count;
}
