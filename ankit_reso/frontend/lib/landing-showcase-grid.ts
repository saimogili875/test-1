export function getShowcaseCardGridClass(
  index: number,
  total: number,
  forceMobile = false,
): string {
  if (forceMobile) return '';
  if (total % 2 === 1 && index === total - 1) {
    return 'md:col-span-2';
  }
  return '';
}
