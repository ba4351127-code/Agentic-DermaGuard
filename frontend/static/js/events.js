// Fetch supports the server's bearer header and Last-Event-ID on reconnection.
export async function events(ctx, path, id, signal, receive, disconnected) {
  let sequence = 0;
  while (!signal.aborted) {
    try {
      const res = await ctx.request(path, {
        signal,
        headers: {
          Accept: "text/event-stream",
          "Last-Event-ID": String(sequence),
        },
      });
      if (!res.headers.get("content-type")?.includes("text/event-stream"))
        return;
      const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
      let pending = "";
      while (!signal.aborted) {
        const { value, done } = await reader.read();
        if (done) break;
        pending += value;
        if (pending.length > 262144) throw Error("Event frame too large.");
        let split;
        while ((split = /\r?\n\r?\n/.exec(pending))) {
          const frame = pending.slice(0, split.index);
          pending = pending.slice(split.index + split[0].length);
          const lines = frame
            .split(/\r?\n/)
            .filter((line) => line.startsWith("data:"))
            .map((line) => line.slice(5).trimStart());
          if (!lines.length) continue;
          let event;
          try {
            event = JSON.parse(lines.join("\n"));
          } catch {
            continue;
          }
          if (
            event.screening_id !== id ||
            !Number.isInteger(event.sequence) ||
            event.sequence <= sequence
          )
            continue;
          sequence = event.sequence;
          receive(event);
          if (["completed", "failed"].includes(event.type)) {
            await reader.cancel();
            return;
          }
        }
      }
    } catch {
      if (signal.aborted) return;
    }
    if (signal.aborted) return;
    disconnected();
    await new Promise((resolve) => setTimeout(resolve, 1000));
  }
}
