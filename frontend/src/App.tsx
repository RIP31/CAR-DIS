import { BrowserRouter as Router, Routes, Route } from 'react-router-dom';
import { AuthProvider } from './context/AuthContext';
import { ToastProvider } from './context/ToastContext';
import { WishlistProvider } from './context/WishlistContext';
import { CompareProvider } from './context/CompareContext';
import ProtectedRoute from './routes/ProtectedRoute';
import Home from './pages/Home';
import Login from './pages/Login';
import Register from './pages/Register';
import VehicleListing from './pages/VehicleListing';
import VehicleDetails from './pages/VehicleDetails';
import Profile from './pages/Profile';
import MyPurchases from './pages/MyPurchases';
import Wishlist from './pages/Wishlist';
import Compare from './pages/Compare';
import Invoice from './pages/Invoice';
import AdminDashboard from './pages/AdminDashboard';
import AdminPurchases from './pages/AdminPurchases';
import AddVehicle from './pages/AddVehicle';
import EditVehicle from './pages/EditVehicle';
import NotFound from './pages/NotFound';
import ForgotPassword from './pages/ForgotPassword';
import ResetPassword from './pages/ResetPassword';
import VerifyEmail from './pages/VerifyEmail';

function App() {
  return (
    <ToastProvider>
      <AuthProvider>
        <WishlistProvider>
          <CompareProvider>
            <Router>
              <Routes>
                {/* Public Pages */}
                <Route path="/" element={<Home />} />
                <Route path="/login" element={<Login />} />
                <Route path="/register" element={<Register />} />
                <Route path="/forgot-password" element={<ForgotPassword />} />
                <Route path="/reset-password" element={<ResetPassword />} />
                <Route path="/verify-email" element={<VerifyEmail />} />
                <Route path="/vehicles" element={<VehicleListing />} />
                <Route path="/vehicles/:id" element={<VehicleDetails />} />
                <Route path="/wishlist" element={<Wishlist />} />
                <Route path="/compare" element={<Compare />} />

                {/* Protected User Pages */}
                <Route
                  path="/profile"
                  element={
                    <ProtectedRoute>
                      <Profile />
                    </ProtectedRoute>
                  }
                />
                <Route
                  path="/my-purchases"
                  element={
                    <ProtectedRoute>
                      <MyPurchases />
                    </ProtectedRoute>
                  }
                />
                <Route
                  path="/invoice/:purchaseId"
                  element={
                    <ProtectedRoute>
                      <Invoice />
                    </ProtectedRoute>
                  }
                />

                {/* Protected Admin Pages */}
                <Route
                  path="/admin"
                  element={
                    <ProtectedRoute requiredRole="ADMIN">
                      <AdminDashboard />
                    </ProtectedRoute>
                  }
                />
                <Route
                  path="/admin/purchases"
                  element={
                    <ProtectedRoute requiredRole="ADMIN">
                      <AdminPurchases />
                    </ProtectedRoute>
                  }
                />
                <Route
                  path="/admin/add-vehicle"
                  element={
                    <ProtectedRoute requiredRole="ADMIN">
                      <AddVehicle />
                    </ProtectedRoute>
                  }
                />
                <Route
                  path="/admin/edit-vehicle/:id"
                  element={
                    <ProtectedRoute requiredRole="ADMIN">
                      <EditVehicle />
                    </ProtectedRoute>
                  }
                />

                {/* Fallback 404 Page */}
                <Route path="*" element={<NotFound />} />
              </Routes>
            </Router>
          </CompareProvider>
        </WishlistProvider>
      </AuthProvider>
    </ToastProvider>
  );
}

export default App;
