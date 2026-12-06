export const staticReports = import.meta.env.MODE === 'static-reports';

export function reportUrl(name, dataset = 'default') {
  if (staticReports) return '/reports/' + name + (dataset === 'default' ? '' : '-' + dataset) + '.json';
  return '/api/evaluation/' + name + (dataset === 'default' ? '' : '?dataset=' + encodeURIComponent(dataset));
}
