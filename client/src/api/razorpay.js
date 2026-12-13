let loader
export function loadRazorpay(){
  if(window.Razorpay)return Promise.resolve(window.Razorpay)
  if(!loader)loader=new Promise((resolve,reject)=>{
    const script=document.createElement('script')
    script.src='https://checkout.razorpay.com/v1/checkout.js'
    script.async=true
    const timer=setTimeout(()=>{script.remove();loader=null;reject(new Error('Payment checkout timed out. Try again.'))},15000)
    script.onload=()=>{clearTimeout(timer);if(window.Razorpay)resolve(window.Razorpay);else{loader=null;reject(new Error('Payment checkout unavailable.'))}}
    script.onerror=()=>{clearTimeout(timer);script.remove();loader=null;reject(new Error('Unable to load payment checkout.'))}
    document.head.appendChild(script)
  })
  return loader
}
