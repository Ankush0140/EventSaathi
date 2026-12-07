// Keep one dashboard read in flight. A completed write invalidates any older read.
export function createDashboardSync({ load, onSnapshot, onState }) {
  let tag;
  let generation = 0;
  let active;
  let stopped = false;
  let controller;

  async function drain() {
    let startedAt;
    do {
      startedAt = generation;
      controller = new AbortController();
      try {
        const result = await load(tag, controller.signal);
        if (!stopped && startedAt === generation) {
          tag = result.tag;
          if (result.snapshot) onSnapshot(result.snapshot);
          onState('synced', new Date());
        }
      } catch (error) {
        if (!stopped && startedAt === generation) {
          if (error.status === 401 || error.status === 404) {
            tag = undefined;
            onSnapshot(null);
          }
          onState('unavailable', null, error.message);
        }
      }
    } while (!stopped && startedAt !== generation);
  }

  return {
    refresh(afterMutation = false) {
      if (stopped) return Promise.resolve();
      if (afterMutation && active) {
        generation += 1;
        controller?.abort();
      }
      active ??= drain().finally(() => { active = undefined; });
      return active;
    },
    stop() {
      stopped = true;
      controller?.abort();
    },
  };
}

export function isOverdue(task, now = Date.now()) {
  return task.status !== 'completed' && Date.parse(task.due_at) < now;
}

export function myTasks(tasks, userId) {
  return tasks.filter(task => task.assignee_user_id === userId || task.assignee_user_id === null);
}
