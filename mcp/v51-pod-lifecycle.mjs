export function createPodLifecycle(status, podId, apiKey, request = fetch) {
  if (!/^[a-z0-9-]+$/i.test(podId || '') || !apiKey) return;

  let pending = false;
  const resource = 'https://api.runpod.io/v2/pods/' + podId;

  async function change(action, allowActive) {
    if (pending) throw Error('A shutdown request for this Pod is already in progress.');
    pending = true;
    let accepted = false;
    try {
      if (!allowActive) {
        const queue = await status();
        if (queue.active !== 0 || queue.pending !== 0) {
          throw Error('The queue is busy or unavailable. Wait for it to be empty, or explicitly allow interruption.');
        }
      }
      const stop = action === 'stop';
      const headers = { Authorization: 'Bearer ' + apiKey };
      if (stop) headers['Content-Type'] = 'application/json';
      const response = await request(stop ? resource + '/action' : resource, {
        method: stop ? 'POST' : 'DELETE',
        headers,
        ...(stop && { body: JSON.stringify({ action: 'stop' }) }),
        redirect: 'error',
        signal: AbortSignal.timeout(15000),
      });
      if (!response.ok) {
        throw Error(`RunPod rejected ${action} for this Pod (HTTP ${response.status}). Check Pod state and permissions in RunPod.`);
      }
      accepted = true;
      return { pod_id: podId, action, accepted };
    } finally {
      if (!accepted) pending = false;
    }
  }

  return change;
}
