import React, { useState, useEffect, Suspense, lazy } from 'react';
import { StoreProvider, useStore } from './context/StoreContext';
import { AdminProvider, useAdmin } from './context/AdminContext';
import { api, novaChatSessionKey } from './api/client';

// Shared
import Header from './components/shared/Header';

// Storefront Components
import HeroSection from './components/storefront/HeroSection';
import ProductCatalog from './components/storefront/ProductCatalog';
import InnovationStories from './components/storefront/InnovationStories';
import NovaCopilot from './components/storefront/NovaCopilot';
import CartDrawer from './components/storefront/CartDrawer';
import OrdersModal from './components/storefront/OrdersModal';
import RazorpayConfigModal from './components/storefront/RazorpayConfigModal';
import UserSwitchModal from './components/storefront/UserSwitchModal';

// Admin Components
const AdminSidebar = lazy(() => import('./components/admin/AdminSidebar'));
const OverviewTab = lazy(() => import('./components/admin/OverviewTab'));
const ActivityPanel = lazy(() => import('./components/admin/ActivityPanel'));
const CampaignsTab = lazy(() => import('./components/admin/CampaignsTab'));
const AuditTrailTab = lazy(() => import('./components/admin/AuditTrailTab'));
const TreasuryTab = lazy(() => import('./components/admin/TreasuryTab'));
const BuyersTab = lazy(() => import('./components/admin/BuyersTab'));
const AgentsTab = lazy(() => import('./components/admin/AgentsTab'));
const OrdersTab = lazy(() => import('./components/admin/OrdersTab'));
const InventoryTab = lazy(() => import('./components/admin/InventoryTab'));
const RefundsTab = lazy(() => import('./components/admin/RefundsTab'));
const ReviewsTab = lazy(() => import('./components/admin/ReviewsTab'));
const CEOChatTab = lazy(() => import('./components/admin/CEOChatTab'));
const SalaryNegotiationModal = lazy(() => import('./components/admin/SalaryNegotiationModal'));
const AddProductModal = lazy(() => import('./components/admin/AddProductModal'));
const BulkPriceModal = lazy(() => import('./components/admin/BulkPriceModal'));
const ResetStoreModal = lazy(() => import('./components/admin/ResetStoreModal'));


const SystemView = lazy(() => import('./SystemView'));
function viewFromPath() {
  return window.location.pathname === '/system' ? 'system' : window.location.pathname.startsWith('/admin') ? 'admin' : 'store';
}

function MainApp() {
  const [currentView, setCurrentView] = useState(viewFromPath);

  const [activeCategory, setActiveCategory] = useState('ALL');
  const [isNovaOpen, setIsNovaOpen] = useState(false);
  const [ownerAccessRequired, setOwnerAccessRequired] = useState(false);
  const [ownerToken, setOwnerToken] = useState('');

  const { toastMessage, currentUser, serviceStatus } = useStore();
  const { activeTab, loadAllAdminData } = useAdmin();

  useEffect(() => {
    if (currentView === 'admin' && serviceStatus) loadAllAdminData();
  }, [currentView, serviceStatus, loadAllAdminData]);

  useEffect(() => {
    const onPopState = () => setCurrentView(viewFromPath());
    const onOwnerAccess = () => setOwnerAccessRequired(true);
    window.addEventListener('popstate', onPopState);
    window.addEventListener('nova:owner-access-required', onOwnerAccess);
    return () => {
      window.removeEventListener('popstate', onPopState);
      window.removeEventListener('nova:owner-access-required', onOwnerAccess);
    };
  }, []);

  useEffect(() => {
    const targetPath = currentView === 'system' ? '/system' : currentView === 'admin' ? '/admin' : '/';
    if (window.location.pathname !== targetPath && window.history.pushState) {
      window.history.pushState(null, '', targetPath);
      window.scrollTo(0, 0);
    }
  }, [currentView]);

  return (
    <div className="app-container">
      {/* Toast Alert Banner */}
      {toastMessage && (
        <div role="status" style={{
          position: 'fixed',
          top: '110px',
          right: '24px',
          zIndex: 999,
          background: toastMessage.type === 'error' ? '#fa5400' : '#111111',
          color: '#ffffff',
          padding: '0.75rem 1.25rem',
          borderRadius: '9999px',
          boxShadow: '0 8px 24px rgba(0,0,0,0.25)',
          fontSize: '0.85rem',
          fontWeight: 700,
          display: 'flex',
          alignItems: 'center',
          gap: '8px',
          animation: 'fade-in 0.2s ease-out'
        }}>
          <span>{toastMessage.msg}</span>
        </div>
      )}

      {/* Nike 3-Tier Header */}
      <Header
        currentView={currentView}
        setCurrentView={setCurrentView}
        activeCategory={activeCategory}
        setActiveCategory={setActiveCategory}
      />

      {currentView === 'system' && <Suspense fallback={<p className="page-width" role="status">Opening the project explorer…</p>}><SystemView navigate={setCurrentView}/></Suspense>}
      {currentView === 'store' && serviceStatus?.access_mode === 'server' && <form className="customer-login" onSubmit={event => {
        event.preventDefault();
        const token = new FormData(event.target).get('token')?.trim();
        if (token) sessionStorage.setItem('novaCustomerToken', token);
        else {
          const key = novaChatSessionKey(currentUser.id);
          const chatSession = sessionStorage.getItem(key);
          if (chatSession) void api.chatHistory(currentUser.id, true, chatSession).catch(() => {});
          sessionStorage.removeItem(key);
          sessionStorage.removeItem('novaCustomerToken');
        }
        location.reload();
      }}>
        <strong>{currentUser.signedIn ? 'Signed in as ' + currentUser.name : 'Customer access'}</strong>
        {!currentUser.signedIn && <input required type="password" name="token" autoComplete="off" placeholder="Customer token" aria-label="Customer access token" />}
        <button type="submit" className="button button-dark">{currentUser.signedIn ? 'Sign out' : 'Sign in'}</button>
      </form>}

      {/* View 1: Customer Storefront (Nike-Style Editorial) */}
      {currentView === 'store' && (
        <main className="store-main">
          {/* Hero Editorial Banner */}
          <HeroSection
            onOpenNova={() => setIsNovaOpen(true)}
            onExploreAgents={() => {
              const el = document.getElementById('innovation-stories-anchor');
              if (el) el.scrollIntoView({ behavior: 'smooth' });
            }}
          />

          {/* Featured Drops Horizontal Snap Carousel */}


          {/* Main Product Catalog & Sticky Sub-Filters */}
          <ProductCatalog
            activeCategory={activeCategory}
            setActiveCategory={setActiveCategory}
          />

          {/* Innovation Stories Section (The 7 Autonomous Agents) */}
          <InnovationStories
            onOpenNova={() => setIsNovaOpen(true)}
          />

          {/* Floating Athletic Nova AI Copilot Capsule & Flyout */}
          <NovaCopilot
            key={'copilot-' + currentUser.id}
            isOpen={isNovaOpen}
            setIsOpen={setIsNovaOpen}
          />

          <footer className="site-footer page-width"><span className="brand"><span className="brand-symbol">✳</span>nova.</span><p>Considered tech. Intelligent commerce.</p><span>Designed for your everyday.</span></footer>
          {/* Modals & Drawers */}
          <CartDrawer key={'bag-' + currentUser.id} />
          <OrdersModal />
          <RazorpayConfigModal />
          <UserSwitchModal />
        </main>
      )}

      {/* View 2: Store Owner Command Studio */}
      {currentView === 'admin' && (
        <Suspense fallback={<p role="status">Loading Operations…</p>}><div className="admin-layout">
          <AdminSidebar onOpenStorefront={() => setCurrentView('store')} />
          <section className="admin-main-view">
            {ownerAccessRequired && (
              <form className="glass-panel owner-access-form" onSubmit={async event => {
                event.preventDefault();
                sessionStorage.setItem('novaAdminToken', ownerToken.trim());
                setOwnerAccessRequired(false);
                setOwnerToken('');
                await loadAllAdminData();
              }}>
                <label htmlFor="owner-token">Owner access token</label>
                <input id="owner-token" type="password" className="form-input" required autoComplete="off"
                  value={ownerToken} onChange={event => setOwnerToken(event.target.value)} />
                <button className="nike-pill-btn accent-volt" type="submit">Unlock Owner Studio</button>
              </form>
            )}

            {activeTab === 'overview' && <OverviewTab />}
            {activeTab === 'activity' && <><div className="ops-heading"><div><span className="eyebrow">LIVE OPERATIONS</span><h1>The activity stream<span>.</span></h1><p>Real agent work, as it happens. Updated every two seconds.</p></div></div><ActivityPanel expanded /></>}
            {activeTab === 'campaigns' && <CampaignsTab />}
            {activeTab === 'audit' && <AuditTrailTab />}
            {activeTab === 'treasury' && <TreasuryTab />}
            {activeTab === 'buyers' && <BuyersTab />}
            {activeTab === 'agents' && <AgentsTab />}
            {activeTab === 'orders' && <OrdersTab />}
            {activeTab === 'inventory' && <InventoryTab />}
            {activeTab === 'refunds' && <RefundsTab />}
            {activeTab === 'reviews' && <ReviewsTab />}
            {activeTab === 'chat' && <CEOChatTab />}
          </section>


          {/* Admin Modals */}
          <SalaryNegotiationModal />
          <AddProductModal />
          <BulkPriceModal />
          <ResetStoreModal />
        </div></Suspense>
      )}
    </div>
  );
}

export default function App() {
  return (
    <StoreProvider>
      <AdminProvider>
        <MainApp />
      </AdminProvider>
    </StoreProvider>
  );
}
