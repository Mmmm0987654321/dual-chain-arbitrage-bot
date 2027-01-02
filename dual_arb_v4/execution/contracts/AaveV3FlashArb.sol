// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;
/** Research prototype. NOT audited/deployed. V2-router-only Aave V3 atomic arbitrage. */
interface IFlashPool { function flashLoanSimple(address,address,uint256,bytes calldata,uint16) external; }
interface IERC20Loan { function balanceOf(address) external view returns(uint256);
  function transfer(address,uint256) external returns(bool); function approve(address,uint256) external returns(bool); }
interface IV2RouterLoan {
  function swapExactTokensForTokens(uint256,uint256,address[] calldata,address,uint256)
    external returns(uint256[] memory);
}
contract AaveV3FlashArb {
  address public immutable owner;
  address public immutable pool;
  address public immutable baseToken;
  address public immutable routerA;
  address public immutable routerB;
  uint256 public immutable maxBorrowUnits;
  mapping(address=>bool) public allowedTokens;
  bool private running;
  uint256 private callbackPremium;
  error Unauthorized(); error Unsafe(); error NotProfitable();
  event TokenPermission(address indexed token,bool allowed);
  event FlashTrade(address indexed token,uint256 borrowed,uint256 premium,uint256 profit);
  struct Order { address token;address buyRouter;address sellRouter;
    uint256 minTokenOut;uint256 minBaseOut;uint256 minProfit;uint256 maxPremiumBps;uint256 deadline; }
  modifier onlyOwner(){if(msg.sender!=owner)revert Unauthorized();_;}
  constructor(address pool_,address base_,address a_,address b_,uint256 maxBorrow_){
    if(pool_==address(0)||base_==address(0)||a_==address(0)||b_==address(0)
       ||a_==b_||maxBorrow_==0||pool_.code.length==0||base_.code.length==0
       ||a_.code.length==0||b_.code.length==0)revert Unsafe();
    owner=msg.sender;pool=pool_;baseToken=base_;routerA=a_;routerB=b_;maxBorrowUnits=maxBorrow_;
  }
  function setAllowedToken(address token,bool allowed)external onlyOwner{
    if(running||token==address(0)||token==baseToken||token.code.length==0)revert Unsafe();
    allowedTokens[token]=allowed;emit TokenPermission(token,allowed);
  }
  function _call(address token,bytes memory data)private{
    (bool ok,bytes memory result)=token.call(data);
    if(!ok||(result.length!=0&&(result.length!=32||!abi.decode(result,(bool)))))revert Unsafe();
  }
  function _approve(address token,address spender,uint256 amount)private{
    _call(token,abi.encodeWithSelector(IERC20Loan.approve.selector,spender,0));
    if(amount>0)_call(token,abi.encodeWithSelector(IERC20Loan.approve.selector,spender,amount));
  }
  function _transfer(address token,address to,uint256 amount)private{
    _call(token,abi.encodeWithSelector(IERC20Loan.transfer.selector,to,amount));
  }
  function begin(address token,address buyRouter,address sellRouter,uint256 amount,
      uint256 minTokenOut,uint256 minBaseOut,uint256 minProfit,uint256 maxPremiumBps,uint256 deadline)
      external onlyOwner {
    if(running||!allowedTokens[token]||amount==0||amount>maxBorrowUnits||minTokenOut==0
       ||minProfit==0||maxPremiumBps>100||buyRouter==sellRouter
       ||!((buyRouter==routerA&&sellRouter==routerB)||(buyRouter==routerB&&sellRouter==routerA))
       ||deadline<block.timestamp||deadline>block.timestamp+90)revert Unsafe();
    uint256 initial=IERC20Loan(baseToken).balanceOf(address(this));
    running=true;
    IFlashPool(pool).flashLoanSimple(address(this),baseToken,amount,
      abi.encode(Order(token,buyRouter,sellRouter,minTokenOut,minBaseOut,minProfit,maxPremiumBps,deadline)),0);
    running=false;
    uint256 afterBalance=IERC20Loan(baseToken).balanceOf(address(this));
    if(afterBalance<initial+minProfit)revert NotProfitable();
    uint256 profit=afterBalance-initial;
    _transfer(baseToken,owner,profit);
    if(IERC20Loan(baseToken).balanceOf(address(this))!=initial)revert Unsafe();
    emit FlashTrade(token,amount,callbackPremium,profit);
    callbackPremium=0;
  }
  function executeOperation(address asset,uint256 amount,uint256 premium,address initiator,bytes calldata params)
      external returns(bool){
    if(msg.sender!=pool||initiator!=address(this)||!running||asset!=baseToken)revert Unauthorized();
    Order memory p=abi.decode(params,(Order));
    if(!allowedTokens[p.token]||p.token==baseToken||p.token.code.length==0||p.buyRouter==p.sellRouter
       ||p.minTokenOut==0||p.minProfit==0
       ||!((p.buyRouter==routerA&&p.sellRouter==routerB)||(p.buyRouter==routerB&&p.sellRouter==routerA))
       ||p.deadline<block.timestamp||p.deadline>block.timestamp+90
       ||premium>(amount*p.maxPremiumBps+9999)/10000)revert Unsafe();
    uint256 beforeBase=IERC20Loan(baseToken).balanceOf(address(this))-amount;
    uint256 beforeToken=IERC20Loan(p.token).balanceOf(address(this));
    _approve(baseToken,p.buyRouter,amount);
    address[] memory path=new address[](2);path[0]=baseToken;path[1]=p.token;
    IV2RouterLoan(p.buyRouter).swapExactTokensForTokens(amount,p.minTokenOut,path,address(this),p.deadline);
    _approve(baseToken,p.buyRouter,0);
    uint256 received=IERC20Loan(p.token).balanceOf(address(this))-beforeToken;
    if(received<p.minTokenOut)revert Unsafe();
    _approve(p.token,p.sellRouter,received);
    path[0]=p.token;path[1]=baseToken;
    IV2RouterLoan(p.sellRouter).swapExactTokensForTokens(received,p.minBaseOut,path,address(this),p.deadline);
    _approve(p.token,p.sellRouter,0);
    uint256 owed=amount+premium;
    callbackPremium=premium;
    if(IERC20Loan(baseToken).balanceOf(address(this))<beforeBase+owed+p.minProfit)revert NotProfitable();
    _approve(baseToken,pool,owed);
    return true;
  }
}
