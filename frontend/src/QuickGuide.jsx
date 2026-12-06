import React from 'react';
import {usualPolicy} from './usualPolicy';
import './quickGuide.css';

export default function QuickGuide() {
  return <div className="quick-guide">
    <p>Think of Stocker as a pretend shop. Play a few days to watch people buy things and deliveries refill the shelves. Try another ordering rule to see what changes.</p>
    <details>
      <summary>Shop words and ordering rules</summary>
      <dl>
        <dt>Demand, stock and sales</dt>
        <dd>If shoppers want 5 bottles, demand is 5. If you have 3 bottles in stock (your inventory), you can sell 3. That leaves 2 unfilled.</dd>
        <dt>SKU</dt><dd>A code for one kind of product, like a bottle of dish soap.</dd>
        <dt>Lead time</dt><dd>How many days a delivery takes to arrive after you order it.</dd>
        <dt>Replay seed</dt><dd>A number that lets you replay the same shopping days with a different rule.</dd>
        <dt>{usualPolicy.label}</dt><dd>Look at recent sales and what’s already on the way. Order more if the shelf is likely to run short.</dd>
        <dt>Fixed reorder point</dt><dd>Count what’s on the shelf and on its way. When that adds up to 10 or fewer, ask for 25 more.</dd>
        <dt>Moving average</dt><dd>Guess tomorrow’s sales from up to 7 recent days. Each day counts equally.</dd>
        <dt>Exponential smoothing</dt><dd>Give newer sales more say. If the old guess was 10 a day and you sold 20 today, the new guess is 13.</dd>
      </dl>
    </details>
  </div>;
}
