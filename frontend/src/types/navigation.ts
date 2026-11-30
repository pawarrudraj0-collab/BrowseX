export type AppView =
  | 'command'
  | 'mission'
  | 'report'
  | 'history'
  | 'approvals'
  | 'settings';

export interface NavigationState {
  view: AppView;
  taskId?: string | null;
}
