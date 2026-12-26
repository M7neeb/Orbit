/** What went wrong, in two parts: reading again only takes back that something could not be read, never why a change was refused. */
export class Trouble {
  protected refusal = $state('');
  protected unread = $state('');
  get problem(): string { return this.refusal || this.unread; }
  set problem(text: string) {
    this.refusal = text;
    if (!text) this.unread = '';
  }
}
