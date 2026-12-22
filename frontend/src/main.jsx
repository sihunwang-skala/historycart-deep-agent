import React from 'react';
import { createRoot } from 'react-dom/client';
import './styles.css';
import Customer from './Customer.jsx';
import Assistant, { Shop } from './Assistant.jsx';
import Phone from './Phone.jsx';
import Admin from './Admin.jsx';
import Agent from './Agent.jsx';
import { startFresh } from './fresh.js';
import { cropLabels } from './crop.js';

startFresh();
cropLabels();

const isAdminPage = location.pathname.startsWith('/admin');
const isShop = location.pathname.startsWith('/shop');
const isAgent = location.pathname.startsWith('/agent');
// Inside the frame the window is phone-sized, so the page draws its own phone layout.
// Every customer screen is phone-shaped: the shopping screen is framed like the talk screen. Only the admin console is wide.
const query = new URLSearchParams(location.search);
const framed = window.self === window.top && window.matchMedia('(min-width: 491px)').matches
  && isShop;
createRoot(document.getElementById('root')).render(framed ? <Phone /> : isAgent ? <Agent /> : isAdminPage ? <Admin /> : isShop ? <Shop /> : <Assistant />);
