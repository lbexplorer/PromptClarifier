export class PromptClarifierController {
  constructor(adapter) {
    this.adapter = adapter;
    this.context = null;
    this.epoch = 0;
    this.stopObserving = null;
  }

  start(onComposerChange) {
    this.stop();
    this.stopObserving = this.adapter.observeComposer((context) => {
      this.epoch += 1;
      this.context = context;
      onComposerChange(context);
    });
  }

  stop() {
    this.stopObserving?.();
    this.stopObserving = null;
    this.context = null;
    this.epoch += 1;
  }

  readPrompt() {
    return this.adapter.readPrompt(this.context);
  }

  writePrompt(text) {
    return this.adapter.writePrompt(text, this.context);
  }

  focusPrompt() {
    this.adapter.focusPrompt(this.context);
  }

  beginRequest(requestId) {
    return {
      requestId,
      input: this.context?.input,
      composerRoot: this.context?.composerRoot,
      mountTarget: this.context?.mountTarget,
      epoch: this.epoch,
    };
  }

  isCurrent(request) {
    return Boolean(
      request
      && request.epoch === this.epoch
      && request.input === this.context?.input
      && request.composerRoot === this.context?.composerRoot
      && request.mountTarget === this.context?.mountTarget
      && this.context?.input?.isConnected
      && this.context?.composerRoot?.isConnected
      && this.context?.mountTarget?.isConnected,
    );
  }

  dispose() {
    this.stop();
    this.adapter.dispose();
  }
}
