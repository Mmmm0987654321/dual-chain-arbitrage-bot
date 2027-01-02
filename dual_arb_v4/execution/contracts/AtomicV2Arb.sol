// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

/// @notice Two V2-compatible DEX swaps in ONE BNB Chain transaction.
/// @dev Prototype source, NOT independently audited. Does not support V3, CLMM,
/// fee-on-transfer, rebasing, or malicious tokens. Pretrade simulation required.
interface IERC20Minimal {
    function balanceOf(address) external view returns (uint256);
    function transfer(address,uint256) external returns (bool);
    function transferFrom(address,address,uint256) external returns (bool);
    function approve(address,uint256) external returns (bool);
}
interface IRouterV2Minimal {
    function swapExactTokensForTokens(uint,uint,address[] calldata,address,uint)
        external returns (uint[] memory amounts);
}

contract AtomicV2Arb {
    address public immutable baseToken;
    address public immutable routerA;
    address public immutable routerB;
    uint256 private entered;
    error InvalidArgument();
    error TransferFailed();
    error InsufficientProfit(uint256 got, uint256 required);
    error Reentered();

    constructor(address base_, address routerA_, address routerB_) {
        if (base_ == address(0) || routerA_ == address(0) || routerB_ == address(0)
            || routerA_ == routerB_ || base_.code.length == 0
            || routerA_.code.length == 0 || routerB_.code.length == 0) revert InvalidArgument();
        baseToken = base_;
        routerA = routerA_;
        routerB = routerB_;
    }
    modifier nonReentrant() {
        if (entered != 0) revert Reentered();
        entered = 1;
        _;
        entered = 0;
    }
    function safeTransfer(address token, address to, uint256 amount) private {
        (bool ok,bytes memory res) = token.call(abi.encodeWithSelector(IERC20Minimal.transfer.selector,to,amount));
        if (!ok || (res.length > 0 && (res.length != 32 || !abi.decode(res,(bool))))) revert TransferFailed();
    }
    function safeTransferFrom(address token,address from,address to,uint256 amount) private {
        (bool ok,bytes memory res) = token.call(abi.encodeWithSelector(IERC20Minimal.transferFrom.selector,from,to,amount));
        if (!ok || (res.length > 0 && (res.length != 32 || !abi.decode(res,(bool))))) revert TransferFailed();
    }
    function safeApprove(address token,address spender,uint256 amount) private {
        (bool ok,bytes memory res)=token.call(abi.encodeWithSelector(IERC20Minimal.approve.selector,spender,amount));
        if (!ok || (res.length>0 && (res.length!=32 || !abi.decode(res,(bool))))) revert TransferFailed();
    }
    function runAtomic(
        address token, address buyRouter, address sellRouter, uint256 amountIn,
        uint256 minTokenOut, uint256 minBaseOut, uint256 minProfit, uint256 deadline
    ) external nonReentrant returns (uint256 profit) {
        if (block.timestamp > deadline || deadline > block.timestamp + 120
            || token == address(0) || token == baseToken || token.code.length == 0
            || amountIn == 0 || minTokenOut == 0 || minBaseOut < amountIn + minProfit
            || buyRouter == sellRouter
            || !((buyRouter == routerA && sellRouter == routerB)
              || (buyRouter == routerB && sellRouter == routerA))) revert InvalidArgument();
        uint256 baseBefore=IERC20Minimal(baseToken).balanceOf(address(this));
        uint256 tokenBefore=IERC20Minimal(token).balanceOf(address(this));
        safeTransferFrom(baseToken,msg.sender,address(this),amountIn);
        if (IERC20Minimal(baseToken).balanceOf(address(this))-baseBefore != amountIn) revert TransferFailed();
        safeApprove(baseToken,buyRouter,0);
        safeApprove(baseToken,buyRouter,amountIn);
        address[] memory p=new address[](2);
        p[0]=baseToken; p[1]=token;
        IRouterV2Minimal(buyRouter).swapExactTokensForTokens(amountIn,minTokenOut,p,address(this),deadline);
        safeApprove(baseToken,buyRouter,0);
        uint256 tokenReceived=IERC20Minimal(token).balanceOf(address(this))-tokenBefore;
        if (tokenReceived<minTokenOut) revert TransferFailed();
        safeApprove(token,sellRouter,0);
        safeApprove(token,sellRouter,tokenReceived);
        p[0]=token; p[1]=baseToken;
        IRouterV2Minimal(sellRouter).swapExactTokensForTokens(tokenReceived,minBaseOut,p,address(this),deadline);
        safeApprove(token,sellRouter,0);
        uint256 baseReceived=IERC20Minimal(baseToken).balanceOf(address(this))-baseBefore;
        if(baseReceived < amountIn+minProfit) revert InsufficientProfit(baseReceived,amountIn+minProfit);
        profit=baseReceived-amountIn;
        safeTransfer(baseToken,msg.sender,baseReceived);
        if (IERC20Minimal(baseToken).balanceOf(address(this))!=baseBefore) revert TransferFailed();
    }
}
