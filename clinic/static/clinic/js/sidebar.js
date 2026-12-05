(function () {
  const shell = document.getElementById('appShell');
  const btn = document.getElementById('sidebarToggleBtn');
  if (!shell || !btn) return;

  const syncAria = () => {
    const collapsed = shell.classList.contains('sidebar-collapsed');
    btn.setAttribute('aria-expanded', collapsed ? 'false' : 'true');
    btn.title = collapsed ? 'Open navigation menu' : 'Close navigation menu';
  };

  syncAria();

  btn.addEventListener('click', function () {
    shell.classList.toggle('sidebar-collapsed');
    const collapsed = shell.classList.contains('sidebar-collapsed');
    localStorage.setItem('clinicSidebarCollapsed', collapsed ? '1' : '0');
    syncAria();
  });
})();
